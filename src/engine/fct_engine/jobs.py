"""Feldolgozási feladatok (jobs) közös életciklusa.

Cél:
    Egységes, auditált feladatkezelés minden feldolgozási lépéshez (M2
    képkocka, M3 layout, később OCR stb.) – plan.md 6.6:
    idempotens újrafuttatás, megszakításkor ``CANCELLED``, újraindítás csak
    explicit ``resume`` kéréssel, duplikált eredmény nélkül.

Életciklus:
    1. :func:`begin_job` – az idempotencia-kulcs (bizonyíték + feladatfajta +
       pipeline-azonosító + konfiguráció-hash) alapján kész feladatot
       újrahasznosít, befejezetlen után ``resume`` nélkül megtagadja az
       indítást, különben új ``RUNNING`` feladatot rögzít.
    2. A hívó a staging mappába dolgozik, és egy tranzakcióban véglegesít.
    3. Hiba / megszakítás esetén :func:`set_job_status` + :func:`remove_tree`.

Korlátozások:
    A staging mappák kizárólag a feladat által létrehozott fájlokat
    tartalmazhatják; a :func:`remove_tree` csak ilyenre hívható.
"""

from __future__ import annotations

import os
import shutil
import stat
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from fct_engine import PIPELINE_ID
from fct_engine.errors import FctError, ProcessingError, UsageError
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso


class CancelledByUser(Exception):  # noqa: N818 - szándékos név: nem hiba, hanem kért leállás
    """A felhasználó a feldolgozás leállítását kérte."""


@dataclass(frozen=True)
class JobStart:
    """A :func:`begin_job` eredménye.

    Attributes:
        job_id: Az új vagy a meglévő (kész) feladat azonosítója.
        reused: Igaz, ha egy kész feladatot kell újrahasznosítani.
        status: Újrahasznosításnál a kész feladat állapota, különben ``RUNNING``.
    """

    job_id: str
    reused: bool
    status: str


def remove_tree(path: Path) -> None:
    """Eltávolít egy saját staging/kimeneti mappát (csak olvasható fájlokkal együtt).

    Args:
        path: A törlendő mappa; csak feladat által létrehozott mappára hívható.
    """
    if not path.exists():
        return
    for item in path.iterdir():
        os.chmod(item, stat.S_IREAD | stat.S_IWRITE)
    shutil.rmtree(path)


def set_job_status(
    case: CaseHandle,
    job_id: str,
    status: str,
    *,
    examiner: str,
    action: str,
    error: FctError | None = None,
    details: Mapping[str, object] | None = None,
) -> None:
    """Frissíti a feladat állapotát, és auditálja egy tranzakcióban."""
    with db.transaction(case.conn):
        case.conn.execute(
            "UPDATE jobs SET status = ?, finished_utc = ?, error_code = ?, error_message = ? "
            "WHERE job_id = ?",
            (status, utc_now_iso(), error.code if error else None,
             error.message if error else None, job_id),
        )
        audit.append_event(
            case.conn, actor=examiner, action=action, object_id=job_id,
            details={"status": status, "error_code": error.code if error else None,
                     **dict(details or {})},
        )


def begin_job(
    case: CaseHandle,
    evidence_id: str,
    *,
    kind: str,
    config_sha256: str,
    examiner: str,
    resume: bool,
    staging_root: Path,
    audit_details: Mapping[str, object],
) -> JobStart:
    """Elindít (vagy újrahasznosít) egy feladatot az idempotencia-szabályok szerint.

    Args:
        case: A megnyitott ügy.
        evidence_id: A feldolgozott bizonyíték.
        kind: A feladat fajtája (pl. ``"frames"``, ``"layout"``).
        config_sha256: A feladat konfigurációjának lenyomata.
        examiner: A vizsgáló azonosítója.
        resume: Befejezetlen korábbi feladat utáni újraindítás engedélyezése.
        staging_root: A feladat staging mappáinak szülője (``<job_id>.part``).
        audit_details: A ``process_start`` audit esemény részletei.

    Returns:
        A :class:`JobStart` eredmény.

    Raises:
        UsageError: Befejezetlen korábbi feladat ``resume`` nélkül.
    """
    previous = case.conn.execute(
        "SELECT job_id, status FROM jobs WHERE evidence_id = ? AND kind = ? AND pipeline_id = ? "
        "AND config_sha256 = ? ORDER BY created_utc DESC LIMIT 1",
        (evidence_id, kind, PIPELINE_ID, config_sha256),
    ).fetchone()
    if previous is not None:
        prev_id, prev_status = str(previous["job_id"]), str(previous["status"])
        if prev_status in ("SUCCEEDED", "PARTIAL"):
            with db.transaction(case.conn):
                audit.append_event(case.conn, actor=examiner, action="process_reused",
                                   object_id=prev_id, details={"kind": kind, "status": prev_status})
            return JobStart(prev_id, True, prev_status)
        if not resume:
            raise UsageError(
                "job_incomplete_resume_required",
                "Ehhez a bizonyítékhoz és konfigurációhoz van befejezetlen feladat; "
                "újraindításhoz add meg a --resume kapcsolót.",
                {"job_id": prev_id, "status": prev_status, "kind": kind},
            )
        if prev_status == "RUNNING":
            # Összeomlott futás maradványa: lezárjuk, a staging adatot eldobjuk.
            set_job_status(case, prev_id, "FAILED", examiner=examiner, action="process_abandoned",
                           error=ProcessingError("abandoned",
                                                 "Félbemaradt futás, resume felülírta."))
        remove_tree(staging_root / f"{prev_id}.part")

    job_id = str(uuid.uuid4())
    now = utc_now_iso()
    with db.transaction(case.conn):
        case.conn.execute(
            "INSERT INTO jobs (job_id, case_id, evidence_id, kind, status, pipeline_id, "
            "config_sha256, created_utc, started_utc) VALUES (?, ?, ?, ?, 'RUNNING', ?, ?, ?, ?)",
            (job_id, case.case_id, evidence_id, kind, PIPELINE_ID, config_sha256, now, now),
        )
        audit.append_event(
            case.conn, actor=examiner, action="process_start", object_id=job_id,
            details={"evidence_id": evidence_id, "kind": kind, "pipeline_id": PIPELINE_ID,
                     "config_sha256": config_sha256, "resume": resume, **dict(audit_details)},
        )
    return JobStart(job_id, False, "RUNNING")


def fail_job(case: CaseHandle, job_id: str, examiner: str, error: BaseException,
             *cleanup: Path) -> None:
    """Hiba vagy megszakítás után takarít, és lezárja a feladatot.

    Args:
        case: A megnyitott ügy.
        job_id: A feladat.
        examiner: A vizsgáló azonosítója.
        error: A kiváltó kivétel (megszakításnál ``CANCELLED`` lesz az állapot).
        *cleanup: Törlendő saját staging/kimeneti mappák.
    """
    for path in cleanup:
        remove_tree(path)
    if isinstance(error, CancelledByUser | KeyboardInterrupt):
        set_job_status(case, job_id, "CANCELLED", examiner=examiner, action="process_cancelled")
    elif isinstance(error, FctError):
        set_job_status(case, job_id, "FAILED", examiner=examiner, action="process_failed",
                       error=error)
    else:
        set_job_status(case, job_id, "FAILED", examiner=examiner, action="process_failed",
                       error=ProcessingError("unexpected_error", "Váratlan feldolgozási hiba."))
