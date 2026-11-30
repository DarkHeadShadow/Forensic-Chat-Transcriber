"""Ügymappa létrehozása és megnyitása.

Cél:
    A plan.md 4. szakaszában rögzített ügymappa-szerkezet kezelése:
    ``case.json``, ``evidence/``, ``derived/frames/``, ``derived/crops/``,
    ``db/case.sqlite``, ``audit/``, ``exports/``, ``tmp/``.

Felelősség:
    - Új ügy: mappák, adatbázis-séma, ``cases`` rekord, audit esemény,
      végül a ``case.json`` atomikus kiírása.
    - Meglévő ügy: ``case.json`` beolvasása, sémaverzió-ellenőrzés, hiányzó
      migrációk alkalmazása (auditálva), az ügyazonosító egyeztetése.

Korlátozások:
    - Meglévő, nem üres mappába nem hozunk létre ügyet (nem írunk felül
      felhasználói adatot – plan.md 1. szakasz).
    - Szimbolikus link / junction ügymappaként nem fogadható el, mert az
      ügyadat így váratlan helyre kerülhetne.
    - Az ügymappa ACL-alapú védelme (plan.md 5. szakasz) még nincs
      automatizálva; lásd docs/SECURITY.md.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType

from fct_engine import __version__
from fct_engine.errors import InputError, ProcessingError
from fct_engine.storage import audit, db, migrations
from fct_engine.timestamps import utc_now_iso

#: Az ügyleíró fájl neve az ügymappa gyökerében.
CASE_FILE = "case.json"

#: A ``case.json`` formátumazonosítója; eltérés esetén nem nyitjuk meg.
CASE_SCHEMA = "fct.case/1"

#: Az ügymappa kötelező alkönyvtárai (a plan.md 4. szakasza szerint).
CASE_SUBDIRS: tuple[str, ...] = (
    "evidence",
    "derived/frames",
    "derived/crops",
    "db",
    "audit",
    "exports",
    "tmp",
)

#: Az adatbázis relatív útvonala.
DB_RELPATH = "db/case.sqlite"


@dataclass
class CaseHandle:
    """Megnyitott ügy: gyökérmappa, azonosító és írható adatbázis-kapcsolat.

    Kontextuskezelőként használható; kilépéskor lezárja a kapcsolatot.

    Attributes:
        root: Az ügymappa abszolút útvonala.
        case_id: Az ügy UUID-ja.
        conn: Írható SQLite kapcsolat (a worker az egyetlen író).
    """

    root: Path
    case_id: str
    conn: sqlite3.Connection

    @property
    def evidence_dir(self) -> Path:
        """A bizonyíték-munkapéldányok mappája."""
        return self.root / "evidence"

    @property
    def tmp_dir(self) -> Path:
        """Ideiglenes (staging) mappa az ügyön belül.

        Azért az ügymappán belül van, hogy a véglegesítő ``os.replace``
        ugyanazon a köteten, atomikusan történjen.
        """
        return self.root / "tmp"

    def close(self) -> None:
        """Lezárja az adatbázis-kapcsolatot."""
        self.conn.close()

    def __enter__(self) -> CaseHandle:
        """Kontextuskezelő belépés: önmagát adja vissza."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Kontextuskezelő kilépés: kapcsolat lezárása, kivételt nem nyel el."""
        self.close()


def _reject_link(path: Path) -> None:
    """Elutasítja a szimbolikus linket vagy junctiont ügymappaként.

    Args:
        path: A vizsgált útvonal.

    Raises:
        InputError: Ha az útvonal link vagy junction.
    """
    if path.is_symlink() or path.is_junction():
        raise InputError(
            "case_dir_is_link",
            "Az ügymappa nem lehet szimbolikus link vagy junction.",
            {"case_dir": str(path)},
        )


def init_case(case_dir: Path, *, examiner: str, name: str | None = None) -> CaseHandle:
    """Új ügyet hoz létre.

    Args:
        case_dir: Az új ügymappa; nem létezhet, vagy üresnek kell lennie.
        examiner: A létrehozó vizsgáló azonosítója (auditba kerül).
        name: Opcionális, emberi olvasásra szánt ügynév.

    Returns:
        A megnyitott új ügy.

    Raises:
        InputError: A mappa nem üres, link, vagy fájl.
        ProcessingError: Adatbázis- vagy fájlrendszerhiba.
    """
    root = case_dir.absolute()
    if root.exists() or root.is_symlink():
        _reject_link(root)
        if not root.is_dir():
            raise InputError(
                "case_dir_not_dir", "Az ügymappa helyén fájl van.", {"case_dir": str(root)}
            )
        if any(root.iterdir()):
            raise InputError(
                "case_dir_not_empty",
                "Az ügymappa nem üres; meglévő adatot nem írunk felül.",
                {"case_dir": str(root)},
            )
    for sub in CASE_SUBDIRS:
        (root / sub).mkdir(parents=True, exist_ok=True)

    case_id = str(uuid.uuid4())
    created = utc_now_iso()
    conn = db.connect(root / DB_RELPATH)
    try:
        migrations.apply_migrations(conn)
        with db.transaction(conn):
            conn.execute(
                "INSERT INTO cases (case_id, name, created_utc, created_by, engine_version) "
                "VALUES (?, ?, ?, ?, ?)",
                (case_id, name, created, examiner, __version__),
            )
            audit.append_event(
                conn,
                actor=examiner,
                action="case_init",
                object_id=case_id,
                details={"engine_version": __version__, "name": name},
            )
        # A case.json az utolsó lépés: csak teljesen felépített ügy kap
        # leírót, így félbeszakadt létrehozás nem tűnik érvényes ügynek.
        _write_case_file(
            root,
            {
                "schema": CASE_SCHEMA,
                "case_id": case_id,
                "name": name,
                "created_utc": created,
                "engine_version": __version__,
                "database": DB_RELPATH,
            },
        )
    except BaseException:
        conn.close()
        raise
    return CaseHandle(root=root, case_id=case_id, conn=conn)


def _write_case_file(root: Path, content: dict[str, object]) -> None:
    """Atomikusan kiírja a ``case.json`` fájlt.

    Előbb ideiglenes fájlba ír (kizárólagos létrehozással), fsync-el, majd
    ``os.replace``-szel nevezi át, így olvasó soha nem lát félkész fájlt.

    Args:
        root: Az ügymappa.
        content: A kiírandó tartalom.
    """
    target = root / CASE_FILE
    temp = root / "tmp" / f"{CASE_FILE}.{uuid.uuid4().hex}.part"
    with temp.open("x", encoding="utf-8") as handle:
        json.dump(content, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    db.atomic_replace(temp, target)
    db.fsync_directory(root)


def open_case(case_dir: Path, *, examiner: str) -> CaseHandle:
    """Megnyit egy meglévő ügyet íráshoz.

    Args:
        case_dir: Az ügymappa.
        examiner: A megnyitó vizsgáló (a sémafrissítés auditjához).

    Returns:
        A megnyitott ügy.

    Raises:
        InputError: Hiányzó/érvénytelen ``case.json``, vagy link.
        ProcessingError: Az adatbázis ügyazonosítója nem egyezik.
    """
    root = case_dir.absolute()
    _reject_link(root)
    case_file = root / CASE_FILE
    if not case_file.is_file():
        raise InputError(
            "case_not_found",
            "Nem található FCT ügy ebben a mappában.",
            {"case_dir": str(root)},
        )
    try:
        meta = json.loads(case_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputError("case_file_invalid", "A case.json nem érvényes JSON.") from exc
    if not isinstance(meta, dict) or meta.get("schema") != CASE_SCHEMA:
        raise InputError(
            "case_file_schema", "Ismeretlen case.json formátum.", {"expected": CASE_SCHEMA}
        )
    case_id = str(meta.get("case_id"))

    conn = db.connect(root / DB_RELPATH)
    try:
        newly = migrations.apply_migrations(conn)
        row = conn.execute("SELECT case_id FROM cases").fetchall()
        if len(row) != 1 or row[0][0] != case_id:
            raise ProcessingError(
                "case_id_mismatch", "A case.json és az adatbázis ügyazonosítója eltér."
            )
        if newly:
            # Sémafrissítés is konfigurációváltozás: auditálni kell.
            with db.transaction(conn):
                audit.append_event(
                    conn,
                    actor=examiner,
                    action="schema_migrated",
                    object_id=case_id,
                    details={"applied_versions": newly, "engine_version": __version__},
                )
    except BaseException:
        conn.close()
        raise
    return CaseHandle(root=root, case_id=case_id, conn=conn)
