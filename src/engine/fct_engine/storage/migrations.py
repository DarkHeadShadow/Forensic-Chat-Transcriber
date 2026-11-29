r"""Számozott sémamigrációk betöltése és alkalmazása.

Cél:
    Az ügyadatbázis sémájának reprodukálható, ellenőrzött felépítése
    (plan.md 5. szakasz: ``schema_migrations`` tábla).

Felelősség:
    - A csomagba ágyazott ``sql/NNNN_nev.sql`` fájlok betöltése.
    - Minden migráció pontosan egyszer, saját tranzakcióban fut le.
    - Az alkalmazott migrációk SHA-256 ellenőrzőösszegét rögzítjük; ha egy
      már alkalmazott migrációs fájl később megváltozik, az integritási hiba.
    - Ha az adatbázis újabb sémát hordoz, mint amit a motor ismer, leállunk
      (régebbi motor nem írhat újabb sémájú adatbázisba).

Korlátozások:
    A sorvégeket ellenőrzőösszeg-számítás előtt ``\n``-re normalizáljuk,
    hogy a Git CRLF/LF konverziója ne okozzon hamis riasztást.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from importlib import resources

from fct_engine.errors import IntegrityError, ProcessingError
from fct_engine.timestamps import utc_now_iso

#: Az érvényes migrációs fájlnév mintája: négyjegyű sorszám, kisbetűs név.
#: A szigorú minta miatt a név biztonságosan beilleszthető az SQL-be.
MIGRATION_NAME_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")

#: A verziótábla. A motor hozza létre, mert az első migráció előtt is
#: olvasnia kell.
SCHEMA_MIGRATIONS_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version          INTEGER PRIMARY KEY,
    name             TEXT NOT NULL,
    checksum_sha256  TEXT NOT NULL,
    applied_utc      TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Migration:
    """Egy betöltött migrációs szkript.

    Attributes:
        version: Sorszám (1-től folytonosan növekvő).
        name: A fájl neve kiterjesztés nélkül (pl. ``"0001_initial"``).
        sql: A normalizált (LF sorvégű) SQL szöveg.
    """

    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        """A normalizált SQL szöveg SHA-256 ellenőrzőösszege (hex)."""
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


def load_migrations() -> tuple[Migration, ...]:
    """Betölti a csomagba ágyazott migrációkat sorszám szerint.

    Returns:
        A migrációk rendezett sorozata.

    Raises:
        ProcessingError: Ha a sorszámozás nem folytonos (1, 2, 3, …), vagy
            érvénytelen nevű fájl található – ez csomagolási hiba.
    """
    folder = resources.files("fct_engine.storage").joinpath("sql")
    found: list[Migration] = []
    for entry in folder.iterdir():
        if not entry.name.endswith(".sql"):
            continue
        match = MIGRATION_NAME_RE.match(entry.name)
        if match is None:
            raise ProcessingError(
                "migration_bad_name", "Érvénytelen migrációs fájlnév.", {"file": entry.name}
            )
        text = entry.read_text(encoding="utf-8").replace("\r\n", "\n")
        found.append(Migration(int(match.group(1)), entry.name[:-4], text))
    found.sort(key=lambda m: m.version)
    # Folytonosság: hiányzó sorszám kihagyott sémalépést jelentene.
    for expected, migration in enumerate(found, start=1):
        if migration.version != expected:
            raise ProcessingError(
                "migration_gap",
                "A migrációk sorszámozása nem folytonos.",
                {"expected": expected, "found": migration.version},
            )
    return tuple(found)


def apply_migrations(
    conn: sqlite3.Connection, migrations: tuple[Migration, ...] | None = None
) -> list[int]:
    """Alkalmazza a még hiányzó migrációkat.

    Args:
        conn: Írható, autocommit módú kapcsolat.
        migrations: Az alkalmazandó migrációk; ``None`` esetén a csomagba
            ágyazottak (:func:`load_migrations`). Tesztekben helyettesíthető.

    Returns:
        Az ebben a hívásban újonnan alkalmazott verziószámok listája
        (üres, ha a séma már naprakész – a hívás idempotens).

    Raises:
        IntegrityError: Egy már alkalmazott migráció ellenőrzőösszege eltér.
        ProcessingError: Az adatbázis ismeretlen (újabb) verziót tartalmaz,
            vagy egy migráció SQL hibával leállt.
    """
    known = load_migrations() if migrations is None else migrations
    conn.execute(SCHEMA_MIGRATIONS_DDL)
    applied = {
        int(row[0]): str(row[1])
        for row in conn.execute("SELECT version, checksum_sha256 FROM schema_migrations")
    }

    known_versions = {m.version for m in known}
    unknown = sorted(v for v in applied if v not in known_versions)
    if unknown:
        raise ProcessingError(
            "schema_too_new",
            "Az adatbázis újabb sémaverziót használ, mint amit ez a motor ismer.",
            {"unknown_versions": unknown},
        )

    newly_applied: list[int] = []
    for migration in known:
        if migration.version in applied:
            # Már alkalmazott migráció: csak azt ellenőrizzük, hogy a fájl
            # tartalma azóta nem változott-e.
            if applied[migration.version] != migration.checksum:
                raise IntegrityError(
                    "migration_checksum_mismatch",
                    "Egy már alkalmazott migráció tartalma megváltozott.",
                    {"version": migration.version, "name": migration.name},
                )
            continue
        _apply_one(conn, migration)
        newly_applied.append(migration.version)
    return newly_applied


def _apply_one(conn: sqlite3.Connection, migration: Migration) -> None:
    """Egyetlen migrációt futtat le egy tranzakcióban, a verzió rögzítésével.

    Az ``executescript`` nem fogad paramétereket, ezért a verziórekordot
    literálként illesztjük be. Ez biztonságos, mert minden érték a motor
    saját, mintával ellenőrzött adata (sorszám, ``[a-z0-9_]`` név, hex hash,
    ISO idő) – felhasználói bemenet nem kerül az SQL-be.

    Args:
        conn: Írható kapcsolat, nyitott tranzakció nélkül.
        migration: Az alkalmazandó migráció.

    Raises:
        ProcessingError: SQL hiba esetén; a tranzakció visszagörgetve.
    """
    record = (
        "INSERT INTO schema_migrations (version, name, checksum_sha256, applied_utc) "  # noqa: S608
        f"VALUES ({migration.version}, '{migration.name}', "
        f"'{migration.checksum}', '{utc_now_iso()}');"
    )
    script = f"BEGIN IMMEDIATE;\n{migration.sql}\n{record}\nCOMMIT;"
    try:
        conn.executescript(script)
    except sqlite3.Error as exc:
        # A félbemaradt migráció nem hagyhat részleges sémát maga után.
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise ProcessingError(
            "migration_failed",
            "A sémamigráció sikertelen.",
            {"version": migration.version, "error": str(exc)},
        ) from exc
