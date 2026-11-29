"""Az ügymappa létrehozásának és megnyitásának egységtesztjei.

Ellenőrzött követelmények (plan.md 1. és 4. szakasz):
    - Az ügymappa szerkezete a terv szerinti.
    - Meglévő, nem üres mappát nem írunk felül.
    - A létrehozás auditált; a megnyitás ellenőrzi az azonosítót.
    - Unicode (ékezetes) útvonal támogatott.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fct_engine.errors import InputError, ProcessingError
from fct_engine.storage import audit
from fct_engine.storage.case import CASE_FILE, CASE_SUBDIRS, CaseHandle, init_case, open_case
from tests_support import EXAMINER


def test_layout_created(case: CaseHandle) -> None:
    """Minden előírt alkönyvtár és a case.json létrejön."""
    for sub in CASE_SUBDIRS:
        assert (case.root / sub).is_dir(), sub
    meta = json.loads((case.root / CASE_FILE).read_text(encoding="utf-8"))
    assert meta["case_id"] == case.case_id
    assert meta["schema"] == "fct.case/1"


def test_init_is_audited(case: CaseHandle) -> None:
    """Az ügy létrehozása az első audit esemény, a lánc ép."""
    row = case.conn.execute("SELECT action, object_id, actor FROM audit_events").fetchone()
    assert tuple(row) == ("case_init", case.case_id, EXAMINER)
    assert audit.verify_chain(case.conn).ok


def test_refuses_non_empty_dir(tmp_path: Path) -> None:
    """Nem üres mappában nem jön létre ügy, és a meglévő fájl érintetlen."""
    target = tmp_path / "foglalt"
    target.mkdir()
    (target / "felhasználói.txt").write_text("adat", encoding="utf-8")
    with pytest.raises(InputError) as info:
        init_case(target, examiner=EXAMINER)
    assert info.value.code == "case_dir_not_empty"
    assert (target / "felhasználói.txt").read_text(encoding="utf-8") == "adat"


def test_open_existing(case: CaseHandle) -> None:
    """A létrehozott ügy újra megnyitható, ugyanazzal az azonosítóval."""
    root = case.root
    case.close()
    with open_case(root, examiner=EXAMINER) as reopened:
        assert reopened.case_id == case.case_id


def test_open_missing_case(tmp_path: Path) -> None:
    """Ügy nélküli mappa megnyitása bemeneti hiba."""
    with pytest.raises(InputError) as info:
        open_case(tmp_path, examiner=EXAMINER)
    assert info.value.code == "case_not_found"


def test_open_detects_case_id_mismatch(case: CaseHandle) -> None:
    """Ha a case.json más ügyre mutat, mint az adatbázis, leállunk."""
    root = case.root
    case.close()
    meta_path = root / CASE_FILE
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["case_id"] = "00000000-0000-0000-0000-000000000000"
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ProcessingError) as info:
        open_case(root, examiner=EXAMINER)
    assert info.value.code == "case_id_mismatch"


def test_open_rejects_unknown_case_schema(case: CaseHandle) -> None:
    """Ismeretlen case.json formátumot nem nyitunk meg."""
    root = case.root
    case.close()
    (root / CASE_FILE).write_text('{"schema": "más/9"}', encoding="utf-8")
    with pytest.raises(InputError) as info:
        open_case(root, examiner=EXAMINER)
    assert info.value.code == "case_file_schema"
