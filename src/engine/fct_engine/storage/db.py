"""SQLite kapcsolatkezelés az ügyadatbázishoz.

Cél:
    Egységesen és biztonságosan beállított SQLite kapcsolat (plan.md 3. és
    5. szakasz, docs/adr/0002-storage.md).

Felelősség:
    - ``foreign_keys=ON`` minden kapcsolaton, ellenőrizve.
    - WAL napló csak helyi lemezen; hálózati meghajtón visszaesés a
      hagyományos (DELETE) naplómódra, mert a WAL megosztott memóriát használ,
      ami hálózati fájlrendszeren nem megbízható.
    - Explicit tranzakciókezelés (``BEGIN IMMEDIATE`` … ``COMMIT``/``ROLLBACK``).
    - Read-only kapcsolat a nem író felhasználóknak (pl. későbbi C# GUI).

Korlátozások:
    A Python worker az adatbázis egyetlen írója (ADR 0002). A kapcsolat
    autocommit (``isolation_level=None``) módban nyílik, így a tranzakció
    határait mindig a kód jelöli ki – nincs rejtett, implicit tranzakció.
"""

from __future__ import annotations

import os
import sqlite3
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from fct_engine.errors import ProcessingError

#: A Windows ``GetDriveTypeW`` visszatérési értéke hálózati meghajtónál.
DRIVE_REMOTE = 4

#: Várakozási idő ezredmásodpercben, ha az adatbázis átmenetileg zárolt
#: (pl. egy olvasó épp checkpointol). Ennyi után hibát kapunk, nem fagyunk le.
BUSY_TIMEOUT_MS = 5000


def _windows_drive_type(root: str) -> int:
    r"""Lekérdezi egy Windows meghajtó típusát a Win32 API-val.

    Args:
        root: A meghajtó gyökere, pl. ``E:\``.

    Returns:
        A ``GetDriveTypeW`` értéke (4 = hálózati meghajtó).
    """
    import ctypes  # Csak Windowson töltjük be; máshol nincs windll.

    windll = getattr(ctypes, "windll")  # noqa: B009 - mypy nem látja a Windows-only attribútumot
    return int(windll.kernel32.GetDriveTypeW(root))


def is_network_path(
    path: Path, get_drive_type: Callable[[str], int] | None = None
) -> bool:
    r"""Eldönti, hogy az útvonal hálózati tárolón van-e.

    Args:
        path: Vizsgált (abszolút) útvonal.
        get_drive_type: Meghajtótípus-lekérdező; ``None`` esetén Windowson a
            Win32 API, más platformon nincs meghajtó-ellenőrzés.

    Returns:
        Igaz, ha UNC útvonal (``\\szerver\megosztás``) vagy hálózati
        meghajtóbetűjel. Bizonytalan esetben (nem Windows, nincs betűjel)
        hamis – a WAL-t ilyenkor a felhasználó felelőssége kizárni.
    """
    text = str(path)
    if text.startswith(("\\\\", "//")):
        return True
    drive = Path(text).drive
    if not drive or not drive.endswith(":"):
        return False
    if get_drive_type is None:
        if sys.platform != "win32":
            return False
        get_drive_type = _windows_drive_type
    return get_drive_type(drive + "\\") == DRIVE_REMOTE


def connect(db_path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    """Megnyitja (íráshoz szükség esetén létrehozza) az ügyadatbázist.

    Args:
        db_path: Az adatbázisfájl útvonala.
        readonly: Igaz esetén csak olvasható kapcsolat (``mode=ro``); a fájlnak
            léteznie kell.

    Returns:
        A beállított kapcsolat ``sqlite3.Row`` sorgyárral.

    Raises:
        ProcessingError: Ha a kapcsolat nem nyitható, vagy a kötelező
            beállítás (foreign_keys) nem kapcsolható be.
    """
    absolute = db_path.absolute()
    # URI formában adjuk át, mert csak így adható meg a read-only mód;
    # az as_uri() az ékezetes/szóközös útvonalakat is helyesen kódolja.
    uri = absolute.as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
    try:
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
    except sqlite3.Error as exc:
        raise ProcessingError(
            "db_open_failed", "Az ügyadatbázis nem nyitható meg.", {"error": str(exc)}
        ) from exc
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA foreign_keys = ON")
    # Az idegen kulcsok kikapcsolt állapota csendes adatkorrupcióhoz vezetne,
    # ezért ellenőrizzük, hogy a beállítás valóban érvényes.
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        conn.close()
        raise ProcessingError(
            "db_foreign_keys_off", "Az idegen kulcs ellenőrzés nem kapcsolható be."
        )
    if not readonly:
        mode = "DELETE" if is_network_path(absolute) else "WAL"
        conn.execute(f"PRAGMA journal_mode = {mode}")
        # FULL szinkronizálás: áramszünet esetén se vesszen el véglegesített
        # audit esemény. A sebességveszteség itt elfogadható.
        conn.execute("PRAGMA synchronous = FULL")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Írási tranzakció kontextuskezelő.

    ``BEGIN IMMEDIATE``-tel indul, így az írási zárat azonnal megszerzi, és
    nem futhat bele később holtpontba. Kivétel esetén ``ROLLBACK``, majd a
    kivétel változatlanul továbbdobódik (nem nyeljük el).

    Args:
        conn: Autocommit módban megnyitott kapcsolat (:func:`connect`).

    Yields:
        Ugyanaz a kapcsolat, a tranzakción belül.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        # BaseException is: megszakításnál (Ctrl+C) sem maradhat nyitott,
        # félkész tranzakció. A kivételt továbbdobjuk.
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def fsync_directory(path: Path) -> None:
    """Megkísérli a könyvtárbejegyzés lemezre írását (POSIX); Windowson no-op.

    Atomikus átnevezés után a könyvtár fsync-je biztosítja, hogy az új név
    áramszünet után is megmaradjon. Windowson a könyvtár nem nyitható meg
    így, és az NTFS metaadat-naplózása ezt egyébként is kezeli.

    Args:
        path: A könyvtár útvonala.
    """
    # os.name-mel ágazunk el (nem sys.platform-mal), hogy a mypy a POSIX ágat
    # Windowson se jelölje elérhetetlennek.
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


#: Az atomikus átnevezés újrapróbálásainak száma és alapvárakozása (s).
REPLACE_ATTEMPTS = 20
REPLACE_DELAY_S = 0.1


def atomic_replace(source: Path, target: Path) -> None:
    """Atomikus átnevezés (``os.replace``) korlátos újrapróbálással.

    Windows alatt a frissen létrehozott fájlokat a víruskereső vagy az
    indexelő rövid ideig megnyitva tarthatja; ilyenkor az átnevezés
    „hozzáférés megtagadva” (``PermissionError``) hibát ad, holott pár
    tizedmásodperc múlva sikerülne (M8 benchmark során talált hiba). Az
    átnevezés ezért legfeljebb ~4 másodpercig, növekvő várakozással újrapróbál;
    tartós hibánál a kivétel változatlanul továbbmegy.

    Args:
        source: A forrás (staging fájl vagy mappa).
        target: A végleges útvonal.

    Raises:
        PermissionError: Ha a hiba az újrapróbálások után is fennáll.
    """
    import time

    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_DELAY_S * min(attempt + 1, 4))

