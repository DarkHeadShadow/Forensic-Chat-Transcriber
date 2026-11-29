"""A hash-láncolt audit napló egységtesztjei.

Ellenőrzött követelmények (plan.md 5. szakasz):
    - Az események láncolódnak (genezis → …), a lánc ellenőrizhető.
    - Esemény módosítása és köztes esemény törlése kimutatható.
    - Az audit tábla alkalmazásszinten append-only (trigger).
    - Kanonikus JSON: kulcssorrendtől független, ékezetes szöveg stabil.

Előfeltételek:
    A manipuláció szimulálásához a teszt eldobja a védelmi triggert – ahogy
    egy közvetlen fájlhozzáféréssel rendelkező támadó tenné.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from fct_engine.storage import audit, db, migrations


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    """Új adatbázis három audit eseménnyel."""
    connection = db.connect(tmp_path / "audit.sqlite")
    migrations.apply_migrations(connection)
    for i in range(3):
        with db.transaction(connection):
            audit.append_event(
                connection, actor="tesztelő", action=f"művelet_{i}", object_id=None,
                details={"sorszám": i, "megjegyzés": "árvíztűrő"},
            )
    return connection


def _drop_guards(conn: sqlite3.Connection) -> None:
    """Eldobja az append-only triggereket (támadó szimulálása)."""
    conn.execute("DROP TRIGGER trg_audit_events_no_update")
    conn.execute("DROP TRIGGER trg_audit_events_no_delete")


def test_chain_valid(conn: sqlite3.Connection) -> None:
    """Érintetlen láncra az ellenőrzés sikeres, az utolsó hash elérhető."""
    result = audit.verify_chain(conn)
    assert result.ok and result.event_count == 3
    last = conn.execute("SELECT event_hash FROM audit_events ORDER BY seq DESC").fetchone()[0]
    assert result.last_hash == last


def test_first_event_links_to_genesis(conn: sqlite3.Connection) -> None:
    """Az első esemény előző hash-e a genezis érték."""
    first = conn.execute("SELECT previous_hash FROM audit_events ORDER BY seq").fetchone()[0]
    assert first == audit.GENESIS_HASH


def test_empty_chain_is_valid(tmp_path: Path) -> None:
    """Üres napló érvényes, nincs utolsó hash."""
    connection = db.connect(tmp_path / "e.sqlite")
    migrations.apply_migrations(connection)
    assert audit.verify_chain(connection) == audit.ChainCheck(True, 0, None)


def test_modified_event_detected(conn: sqlite3.Connection) -> None:
    """Egy esemény részleteinek átírása a 2. eseménynél töri a láncot."""
    _drop_guards(conn)
    conn.execute("UPDATE audit_events SET details_json = '{}' WHERE seq = 2")
    result = audit.verify_chain(conn)
    assert (result.ok, result.first_broken_seq, result.reason) == (
        False, 2, "event_hash_mismatch"
    )


def test_deleted_middle_event_detected(conn: sqlite3.Connection) -> None:
    """Köztes esemény törlése a következő esemény láncszemét töri."""
    _drop_guards(conn)
    conn.execute("DELETE FROM audit_events WHERE seq = 2")
    result = audit.verify_chain(conn)
    assert (result.ok, result.first_broken_seq, result.reason) == (
        False, 3, "previous_hash_mismatch"
    )


def test_append_only_triggers(conn: sqlite3.Connection) -> None:
    """Védelmi triggerek mellett módosítás és törlés nem lehetséges."""
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE audit_events SET actor = 'más'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM audit_events")


def test_append_requires_transaction(conn: sqlite3.Connection) -> None:
    """Tranzakción kívüli hozzáfűzés programozási hiba (nem atomikus lenne)."""
    with pytest.raises(RuntimeError):
        audit.append_event(conn, actor="x", action="y", object_id=None)


def test_canonical_json_is_order_independent() -> None:
    """A kanonikus JSON kulcssorrendtől független, ékezeteket nem escape-el."""
    a = audit.canonical_json({"b": 1, "a": "ő"})
    b = audit.canonical_json({"a": "ő", "b": 1})
    assert a == b == '{"a":"ő","b":1}'


def test_canonical_json_rejects_nan() -> None:
    """NaN nem szabványos JSON, ezért nem kerülhet hash-elt adatba."""
    with pytest.raises(ValueError):
        audit.canonical_json({"x": float("nan")})
