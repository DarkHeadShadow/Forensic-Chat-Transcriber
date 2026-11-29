"""Az ügy integritás-ellenőrzésének (verify) egységtesztjei.

Ellenőrzött követelmények (plan.md 9. szakasz, M1 elfogadás):
    - Érintetlen ügyre a verify sikeres.
    - A munkapéldány módosítását vagy hiányát kimutatja → INVALID állapot.
    - Az eredeti forrás módosítását ``check_source`` esetén kimutatja.
    - Az audit lánc sérülését kimutatja.
    - Maga a verify is auditált.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from fct_engine.evidence.ingest import IngestResult, ingest_file
from fct_engine.evidence.verify import verify_case
from fct_engine.storage.case import CaseHandle
from tests_support import EXAMINER, make_fake_prober, write_png


def _ingest(case: CaseHandle, tmp_path: Path, seed: int = 0, sha512: bool = False) -> IngestResult:
    """Felvesz egy szintetikus PNG-t az ügybe."""
    source = write_png(tmp_path / f"forrás_{seed}.png", seed=seed)
    return ingest_file(
        case, source, examiner=EXAMINER, prober=make_fake_prober(), with_sha512=sha512
    )


def _tamper(path: Path, extra: bytes = b"\x00") -> None:
    """Egy bájtot fűz a fájlhoz (a read-only attribútum levételével)."""
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    with path.open("ab") as handle:
        handle.write(extra)


def test_clean_case_verifies(case: CaseHandle, tmp_path: Path) -> None:
    """Érintetlen ügy: minden VALID, a lánc ép, a verify auditált."""
    _ingest(case, tmp_path, sha512=True)
    report = verify_case(case, examiner=EXAMINER)
    assert report.ok
    assert [c.status for c in report.checks] == ["VALID"]
    last = case.conn.execute("SELECT action FROM audit_events ORDER BY seq DESC").fetchone()
    assert last[0] == "verify"


def test_modified_copy_detected(case: CaseHandle, tmp_path: Path) -> None:
    """A munkapéldány módosítása INVALID állapotot és sikertelen verify-t ad."""
    result = _ingest(case, tmp_path)
    _tamper(case.root / result.stored_relpath)
    report = verify_case(case, examiner=EXAMINER)
    assert not report.ok
    assert report.checks[0].status == "INVALID"
    assert report.checks[0].actual_sha256 != result.sha256
    status = case.conn.execute("SELECT integrity_status FROM evidence").fetchone()[0]
    assert status == "INVALID"


def test_sha512_also_checked(case: CaseHandle, tmp_path: Path) -> None:
    """SHA-512-vel importált bizonyítéknál a SHA-512 is ellenőrzött."""
    _ingest(case, tmp_path, sha512=True)
    # A SHA-512 mezőt közvetlenül nem lehet átírni (trigger), ezért a
    # triggert eldobjuk, hogy egy csak SHA-512 szintű eltérést szimuláljunk.
    case.conn.execute("DROP TRIGGER trg_evidence_identity_immutable")
    case.conn.execute("UPDATE evidence SET sha512 = ?", ("0" * 128,))
    report = verify_case(case, examiner=EXAMINER)
    assert report.checks[0].status == "INVALID"


def test_missing_copy_detected(case: CaseHandle, tmp_path: Path) -> None:
    """Törölt munkapéldány: MISSING, az állapot INVALID."""
    result = _ingest(case, tmp_path)
    copy = case.root / result.stored_relpath
    os.chmod(copy, stat.S_IREAD | stat.S_IWRITE)
    copy.unlink()
    report = verify_case(case, examiner=EXAMINER)
    assert not report.ok
    assert report.checks[0].status == "MISSING"


def test_source_modification_detected(case: CaseHandle, tmp_path: Path) -> None:
    """Az eredeti forrás utólagos módosítását a ``check_source`` kimutatja."""
    _ingest(case, tmp_path, seed=7)
    source = tmp_path / "forrás_7.png"
    assert verify_case(case, examiner=EXAMINER, check_source=True).checks[0].source_status == (
        "MATCH"
    )
    _tamper(source)
    report = verify_case(case, examiner=EXAMINER, check_source=True)
    assert not report.ok
    assert report.checks[0].source_status == "MISMATCH"
    # A munkapéldány ettől még ép.
    assert report.checks[0].status == "VALID"


def test_unavailable_source_is_not_failure(case: CaseHandle, tmp_path: Path) -> None:
    """Elérhetetlen eredeti forrás (pl. leválasztott adathordozó) nem hiba."""
    _ingest(case, tmp_path, seed=8)
    (tmp_path / "forrás_8.png").unlink()
    report = verify_case(case, examiner=EXAMINER, check_source=True)
    assert report.ok
    assert report.checks[0].source_status == "UNAVAILABLE"


def test_broken_audit_chain_detected(case: CaseHandle, tmp_path: Path) -> None:
    """Az audit lánc manipulációja sikertelen verify-t ad, a hely megnevezésével."""
    _ingest(case, tmp_path)
    case.conn.execute("DROP TRIGGER trg_audit_events_no_update")
    case.conn.execute("UPDATE audit_events SET actor = 'más' WHERE seq = 1")
    report = verify_case(case, examiner=EXAMINER)
    assert not report.ok
    assert report.audit_chain.first_broken_seq == 1
