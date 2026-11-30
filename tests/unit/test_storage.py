"""Az ügyadatbázis (séma, migrációk, triggerek, FTS5) egységtesztjei.

Ellenőrzött követelmények (plan.md 5. szakasz, ADR 0002):
    - Minden előírt tábla létrejön; ``foreign_keys`` be van kapcsolva.
    - A migráció idempotens; a megváltozott migráció és az ismeretlen
      (újabb) séma felismerhető.
    - Append-only táblák és a bizonyíték azonosító mezői nem módosíthatók.
    - FTS5: ékezethű és ékezetfüggetlen keresés külön működik.
    - WAL csak helyi lemezen; hálózati útvonal felismerése.

Előfeltételek: a futtató Python sqlite3 modulja FTS5 támogatással épült
(a hivatalos Windows CPython ilyen).
"""

from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

import pytest

from fct_engine.errors import IntegrityError, ProcessingError
from fct_engine.storage import db, migrations

#: A plan.md 5. szakaszában felsorolt táblák (a schema_migrations-szel együtt).
REQUIRED_TABLES = {
    "cases", "evidence", "jobs", "frames", "conversations", "participants",
    "observations", "ocr_attempts", "messages", "message_sources",
    "review_events", "gaps", "attachments", "audit_events", "exports",
    "schema_migrations",
}


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    """Új adatbázis, a migrációk alkalmazása után."""
    connection = db.connect(tmp_path / "case.sqlite")
    migrations.apply_migrations(connection)
    return connection


def test_all_required_tables_exist(conn: sqlite3.Connection) -> None:
    """Minden előírt tábla létezik."""
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert REQUIRED_TABLES <= names


def test_foreign_keys_enforced(conn: sqlite3.Connection) -> None:
    """Nem létező ügyre hivatkozó bizonyíték nem szúrható be (FK aktív)."""
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO jobs (job_id, case_id, kind, status, pipeline_id, config_sha256, "
            "created_utc) VALUES ('j', 'nincs-ilyen-ugy', 'x', 'PENDING', 'p', 'c', 't')"
        )


def test_wal_mode_on_local_disk(conn: sqlite3.Connection) -> None:
    """Helyi lemezen WAL naplómód aktív."""
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_migrations_idempotent(conn: sqlite3.Connection) -> None:
    """Ismételt futtatás nem alkalmaz semmit újra."""
    assert migrations.apply_migrations(conn) == []
    count = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
    assert count == len(migrations.load_migrations())


def test_changed_migration_detected(conn: sqlite3.Connection) -> None:
    """Ha egy alkalmazott migráció tartalma megváltozik, integritási hibát kapunk."""
    original = migrations.load_migrations()
    tampered = (
        migrations.Migration(1, original[0].name, original[0].sql + "\n-- módosítva"),
        *original[1:],
    )
    with pytest.raises(IntegrityError) as info:
        migrations.apply_migrations(conn, tampered)
    assert info.value.code == "migration_checksum_mismatch"


def test_unknown_newer_schema_rejected(conn: sqlite3.Connection) -> None:
    """Ismeretlen (újabb) sémaverziójú adatbázist a motor nem ír."""
    conn.execute(
        "INSERT INTO schema_migrations VALUES (999, '0999_future', 'x', '2099-01-01T00:00:00Z')"
    )
    with pytest.raises(ProcessingError) as info:
        migrations.apply_migrations(conn)
    assert info.value.code == "schema_too_new"


def test_failed_migration_rolls_back(tmp_path: Path) -> None:
    """Hibás migráció után nem marad részleges séma és verziórekord."""
    connection = db.connect(tmp_path / "x.sqlite")
    broken = (migrations.Migration(1, "0001_broken", "CREATE TABLE t (a);\nNEM SQL;"),)
    with pytest.raises(ProcessingError):
        migrations.apply_migrations(connection, broken)
    names = {r[0] for r in connection.execute("SELECT name FROM sqlite_master")}
    assert "t" not in names
    assert connection.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0


def _insert_case_and_evidence(conn: sqlite3.Connection) -> str:
    """Beszúr egy minimális ügyet és bizonyítékot, visszaadja az evidence_id-t."""
    evidence_id = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO cases VALUES ('c1', NULL, 't', 'tesztelő', '0')"
    )
    conn.execute(
        "INSERT INTO evidence (evidence_id, case_id, original_filename, source_path, "
        "stored_relpath, size_bytes, sha256, media_kind, ffprobe_json, imported_utc, "
        "imported_by, engine_version, pipeline_id) "
        "VALUES (?, 'c1', 'a.png', 'C:/a.png', 'evidence/a.png', 1, ?, 'image', '{}', 't', "
        "'tesztelő', '0', 'p')",
        (evidence_id, "a" * 64),
    )
    return evidence_id


def test_evidence_identity_immutable(conn: sqlite3.Connection) -> None:
    """A bizonyíték hash-e nem írható át, a rekord nem törölhető."""
    evidence_id = _insert_case_and_evidence(conn)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        conn.execute(
            "UPDATE evidence SET sha256 = ? WHERE evidence_id = ?", ("b" * 64, evidence_id)
        )
    with pytest.raises(sqlite3.IntegrityError, match="cannot be deleted"):
        conn.execute("DELETE FROM evidence WHERE evidence_id = ?", (evidence_id,))


def test_evidence_integrity_status_updatable(conn: sqlite3.Connection) -> None:
    """Az integritás-állapot (verify eredménye) frissíthető."""
    evidence_id = _insert_case_and_evidence(conn)
    conn.execute(
        "UPDATE evidence SET integrity_status = 'INVALID' WHERE evidence_id = ?", (evidence_id,)
    )
    row = conn.execute("SELECT integrity_status FROM evidence").fetchone()
    assert row[0] == "INVALID"


def test_review_events_append_only(conn: sqlite3.Connection) -> None:
    """A review események táblája nem módosítható és nem törölhető."""
    # Csak a trigger meglétét ellenőrizzük üres táblán végrehajtott
    # utasítással: a BEFORE trigger soronként fut, ezért egy sort beszúrunk.
    _insert_case_and_evidence(conn)
    conn.execute("INSERT INTO conversations (conversation_id, case_id) VALUES ('cv', 'c1')")
    conn.execute(
        "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
        "created_utc, updated_utc) VALUES ('m', 'cv', 0, 'unknown', 't', 't')"
    )
    conn.execute(
        "INSERT INTO review_events (review_event_id, message_id, event_type, examiner, "
        "created_utc, revision_before, revision_after) VALUES ('r', 'm', 'approve', 'e', 't', 1, 2)"
    )
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("UPDATE review_events SET reason = 'x'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        conn.execute("DELETE FROM review_events")


@pytest.mark.parametrize(
    ("table", "query", "expected"),
    [
        # Ékezethű tábla: csak a pontos ékezetes alak talál.
        ("messages_fts", "tükörfúrógép", 1),
        ("messages_fts", "tukorfurogep", 0),
        # Ékezetfüggetlen tábla: mindkét alak talál.
        ("messages_fts_folded", "tükörfúrógép", 1),
        ("messages_fts_folded", "tukorfurogep", 1),
        ("messages_fts_folded", "árvíztűrő", 1),
        ("messages_fts_folded", "arvizturo", 1),
    ],
)
def test_fts5_accent_modes(conn: sqlite3.Connection, table: str, query: str, expected: int) -> None:
    """Az FTS5 ékezethű és ékezetfüggetlen keresése külön, helyesen működik.

    Megjegyzés: a remove_diacritics 2 a magyar hosszú ékezeteket (ő, ű) is
    alapbetűre bontja, ezért a „tűrő” → „turo” keresés is talál.
    """
    conn.execute(
        f"INSERT INTO {table} (message_id, source, body) VALUES (?, ?, ?)",  # noqa: S608
        ("m1", "ocr", "Árvíztűrő tükörfúrógép"),
    )
    hits = conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE {table} MATCH ?", (query,)  # noqa: S608
    ).fetchone()[0]
    assert hits == expected


def test_readonly_connection_cannot_write(tmp_path: Path) -> None:
    """A read-only kapcsolat (pl. későbbi GUI) nem írhat az adatbázisba."""
    path = tmp_path / "ro.sqlite"
    writer = db.connect(path)
    migrations.apply_migrations(writer)
    writer.close()
    reader = db.connect(path, readonly=True)
    with pytest.raises(sqlite3.OperationalError):
        reader.execute("INSERT INTO cases VALUES ('x', NULL, 't', 'e', '0')")


def test_transaction_rolls_back_on_error(conn: sqlite3.Connection) -> None:
    """Kivétel esetén a tranzakció visszagörgetődik, a kivétel továbbdobódik."""
    with pytest.raises(RuntimeError), db.transaction(conn):
        conn.execute("INSERT INTO cases VALUES ('rb', NULL, 't', 'e', '0')")
        raise RuntimeError("szimulált hiba")
    assert conn.execute("SELECT COUNT(*) FROM cases WHERE case_id='rb'").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("path", "drive_type", "expected"),
    [
        (r"\\szerver\megosztás\ügy\db.sqlite", 3, True),  # UNC útvonal
        (r"Z:\ügy\db.sqlite", 4, True),  # hálózati meghajtóbetűjel
        (r"E:\ügy\db.sqlite", 3, False),  # helyi merevlemez
    ],
)
def test_network_path_detection(path: str, drive_type: int, expected: bool) -> None:
    """Hálózati útvonalat felismerünk (ott a WAL nem használható)."""
    assert db.is_network_path(Path(path), get_drive_type=lambda _r: drive_type) is expected


def test_atomic_replace_retries_transient_lock(tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    """Átmeneti zárolás (víruskereső/indexelő) után az átnevezés sikerül; tartós hibánál nem.

    (M8 benchmark során talált hiba: a véglegesítő átnevezés Windows alatt
    „hozzáférés megtagadva” hibával állt le egy frissen írt kivágás-mappán.)
    """
    import os

    from fct_engine.storage import db

    source, target = tmp_path / "staging", tmp_path / "final"
    source.mkdir()
    real = os.replace
    calls = {"n": 0}

    def flaky(a: object, b: object) -> None:
        """Az első két hívás zárolási hibát ad."""
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(5, "Access is denied")
        real(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(db, "REPLACE_DELAY_S", 0.0)
    monkeypatch.setattr(os, "replace", flaky)
    db.atomic_replace(source, target)
    assert target.is_dir() and calls["n"] == 3

    def always(a: object, b: object) -> None:
        """Tartós zárolás."""
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(os, "replace", always)
    (tmp_path / "other").mkdir()
    with pytest.raises(PermissionError):
        db.atomic_replace(tmp_path / "other", tmp_path / "final2")
