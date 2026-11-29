"""A képkocka-feldolgozási feladat (M2 „frames” lépés) vezérlése.

Cél:
    Egy bizonyítékvideó dekódolása, a képkockák adaptív kiválasztása, a
    kiválasztottak PNG-mentése hash-sel, valamint a lefedettségi hiányok
    rögzítése – feladatként, auditáltan, idempotensen (plan.md 6.1, 6.2, 6.6).

Folyamat:
    1. Előfeltétel: a bizonyíték létezik és ``VALID`` állapotú.
    2. Idempotencia-kulcs: bizonyíték + feladatfajta + pipeline-azonosító +
       konfiguráció hash. Kész (``SUCCEEDED``/``PARTIAL``) feladat esetén nem
       dolgozunk újra, a meglévőt adjuk vissza. Befejezetlen (megszakított,
       félbemaradt, hibás) feladat után csak kifejezett ``resume`` kéréssel
       indul új futás (plan.md 6.6) – így nem jönnek létre duplikált képkockák.
    3. Futás: a PNG-k egy ``<job_id>.part`` staging mappába kerülnek; az
       adatbázisba semmi nem íródik a végéig.
    4. Zárás: a bizonyíték munkapéldányát újra hash-eljük (plan.md 5.:
       „ellenőrizd az eredeti hash-t a feldolgozás végén”). Eltérésnél a
       bizonyíték ``INVALID`` lesz, a feladat ``FAILED``.
    5. Véglegesítés: a staging mappa átnevezése, majd a képkockák, gapek és a
       feladat állapota egyetlen tranzakcióban kerül be; hiba esetén a mappa
       törlődik.

Állapotok:
    ``SUCCEEDED`` – hibátlan dekódolás (a homály/gyors görgetés okozta gap
    érvényes eredmény, nem hiba); ``PARTIAL`` – dekódolási hiba, sérült
    képkocka vagy csonkolt stream; ``FAILED``; ``CANCELLED``.

Korlátozások:
    - A képkocka-rekordok a futás végéig memóriában vannak (soronként néhány
      száz bájt), a képek nem; a memóriaigény így gyakorlatilag független a
      videó hosszától.
    - Részleges (checkpointolt) folytatás nincs: a ``resume`` a félbemaradt
      futás staging adatait eldobja, és elölről dolgozik.
"""

from __future__ import annotations

import os
import shutil
import stat
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from fct_engine import PIPELINE_ID
from fct_engine.errors import FctError, InputError, IntegrityError, ProcessingError, UsageError
from fct_engine.evidence.hashing import hash_file
from fct_engine.selection.config import SelectionConfig
from fct_engine.selection.selector import FrameSelector, Gap
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.continuity import INTEGRITY_GAP_REASONS, ContinuityMonitor, merge_gaps
from fct_engine.video.decoder import DecodedFrame, VideoDecoder
from fct_engine.video.frame_store import write_png

#: A feladat fajtája a ``jobs`` táblában.
JOB_KIND = "frames"

#: A képkockák mappája az ügyön belül.
FRAMES_DIR = "derived/frames"

#: Haladásjelző visszahívás: (dekódolt, kiválasztott) darabszám.
ProgressCallback = Callable[[int, int], None]

#: Megszakítás-ellenőrző: igazat ad, ha a felhasználó leállítást kért.
CancelCheck = Callable[[], bool]


@dataclass(frozen=True)
class FrameRecord:
    """Egy kiválasztott, mentett képkocka adatbázis-rekordja (memóriában)."""

    frame_id: str
    stream_index: int
    decode_index: int
    pts: int | None
    time_base_num: int | None
    time_base_den: int | None
    position_us: int | None
    width: int
    height: int
    rotation_deg: int
    png_relpath: str
    sha256: str
    selection_reason: str
    sharpness: float


@dataclass(frozen=True)
class FrameJobResult:
    """A feladat eredménye.

    Attributes:
        job_id: A (meglévő vagy új) feladat azonosítója.
        status: Végállapot.
        reused: Igaz, ha egy korábbi, kész feladat eredményét adtuk vissza.
        frames_decoded: Dekódolt képkockák száma (újrahasznosításnál ``None``).
        frames_selected: Mentett képkockák száma.
        gaps: A rögzített hiányok.
        issues: Dekódolási problémák száma (újrahasznosításnál ``None``).
    """

    job_id: str
    status: str
    reused: bool
    frames_decoded: int | None
    frames_selected: int
    gaps: tuple[Gap, ...] = field(default_factory=tuple)
    issues: int | None = None

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak a CLI gépi kimenetéhez."""
        return {
            "schema": "fct.process_frames/1",
            "job_id": self.job_id,
            "status": self.status,
            "reused": self.reused,
            "frames_decoded": self.frames_decoded,
            "frames_selected": self.frames_selected,
            "decode_issues": self.issues,
            "gaps": [
                {"reason": g.reason, "start_us": g.start_us, "end_us": g.end_us,
                 "uncertainty": g.uncertainty}
                for g in self.gaps
            ],
        }


class CancelledByUser(Exception):  # noqa: N818 - szándékos név: nem hiba, hanem kért leállás
    """A felhasználó a feldolgozás leállítását kérte."""


def _remove_tree(path: Path) -> None:
    """Eltávolít egy saját staging/kimeneti mappát (csak olvasható fájlokkal együtt).

    Args:
        path: A törlendő mappa; csak a pipeline által létrehozott mappára hívható.
    """
    if not path.exists():
        return
    for item in path.iterdir():
        os.chmod(item, stat.S_IREAD | stat.S_IWRITE)
    shutil.rmtree(path)


def _load_evidence(case: CaseHandle, evidence_id: str) -> tuple[Path, str, str | None]:
    """Betölti a bizonyíték munkapéldányának útvonalát és lenyomatait.

    Raises:
        InputError: Nem létező bizonyíték.
        IntegrityError: ``INVALID`` állapotú bizonyíték (nem dolgozható fel).
    """
    row = case.conn.execute(
        "SELECT stored_relpath, sha256, sha512, integrity_status FROM evidence "
        "WHERE evidence_id = ? AND case_id = ?",
        (evidence_id, case.case_id),
    ).fetchone()
    if row is None:
        raise InputError(
            "evidence_not_found", "A bizonyíték nem található.", {"evidence_id": evidence_id}
        )
    if row["integrity_status"] != "VALID":
        raise IntegrityError(
            "evidence_invalid",
            "A bizonyíték integritása sérült (INVALID); nem dolgozható fel.",
            {"evidence_id": evidence_id},
        )
    return case.root / str(row["stored_relpath"]), str(row["sha256"]), row["sha512"]


def _set_job_status(
    case: CaseHandle,
    job_id: str,
    status: str,
    *,
    examiner: str,
    action: str,
    error: FctError | None = None,
    details: dict[str, object] | None = None,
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
                     **(details or {})},
        )


def run_frame_job(
    case: CaseHandle,
    evidence_id: str,
    *,
    examiner: str,
    config: SelectionConfig,
    profile: str,
    resume: bool = False,
    stream_index: int | None = None,
    progress: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
) -> FrameJobResult:
    """Lefuttatja (vagy újrahasznosítja) egy bizonyíték képkocka-feladatát.

    Args:
        case: A megnyitott ügy.
        evidence_id: A feldolgozandó bizonyíték.
        examiner: A vizsgáló azonosítója (audit).
        config: A kiválasztási küszöbök.
        profile: A profil neve (auditba kerül).
        resume: Befejezetlen korábbi feladat utáni újraindítás engedélyezése.
        stream_index: Kifejezetten választott videóstream.
        progress: Opcionális haladásjelző.
        cancel_check: Opcionális megszakítás-ellenőrző (pl. GUI cancel).

    Returns:
        A feladat eredménye.

    Raises:
        UsageError: Befejezetlen korábbi feladat ``resume`` nélkül.
        InputError / IntegrityError / ProcessingError: lásd a modul leírását.
        CancelledByUser, KeyboardInterrupt: megszakítás; a feladat ``CANCELLED``.
    """
    evidence_path, expected_sha256, expected_sha512 = _load_evidence(case, evidence_id)
    config_hash = config.sha256

    # --- Idempotencia -----------------------------------------------------
    previous = case.conn.execute(
        "SELECT job_id, status FROM jobs WHERE evidence_id = ? AND kind = ? AND pipeline_id = ? "
        "AND config_sha256 = ? ORDER BY created_utc DESC LIMIT 1",
        (evidence_id, JOB_KIND, PIPELINE_ID, config_hash),
    ).fetchone()
    if previous is not None:
        prev_id, prev_status = str(previous["job_id"]), str(previous["status"])
        if prev_status in ("SUCCEEDED", "PARTIAL"):
            return _reuse(case, prev_id, prev_status, examiner)
        if not resume:
            raise UsageError(
                "job_incomplete_resume_required",
                "Ehhez a bizonyítékhoz és konfigurációhoz van befejezetlen feladat; "
                "újraindításhoz add meg a --resume kapcsolót.",
                {"job_id": prev_id, "status": prev_status},
            )
        if prev_status == "RUNNING":
            # Összeomlott futás maradványa: lezárjuk, a staging adatot eldobjuk.
            _set_job_status(
                case, prev_id, "FAILED", examiner=examiner, action="process_abandoned",
                error=ProcessingError("abandoned", "Félbemaradt futás, resume felülírta."),
            )
        _remove_tree(case.root / FRAMES_DIR / f"{prev_id}.part")

    # --- Új feladat ----------------------------------------------------------
    job_id = str(uuid.uuid4())
    now = utc_now_iso()
    with db.transaction(case.conn):
        case.conn.execute(
            "INSERT INTO jobs (job_id, case_id, evidence_id, kind, status, pipeline_id, "
            "config_sha256, created_utc, started_utc) VALUES (?, ?, ?, ?, 'RUNNING', ?, ?, ?, ?)",
            (job_id, case.case_id, evidence_id, JOB_KIND, PIPELINE_ID, config_hash, now, now),
        )
        audit.append_event(
            case.conn, actor=examiner, action="process_start", object_id=job_id,
            details={"evidence_id": evidence_id, "kind": JOB_KIND, "pipeline_id": PIPELINE_ID,
                     "profile": profile, "config_sha256": config_hash,
                     "config": config.to_dict(), "resume": resume},
        )

    staging = case.root / FRAMES_DIR / f"{job_id}.part"
    final_dir = case.root / FRAMES_DIR / job_id
    try:
        staging.mkdir(parents=True)
        records, gaps, decoded, issues = _decode_and_select(
            evidence_path, staging, job_id, config, stream_index, progress, cancel_check
        )
        # Záró integritás-ellenőrzés: a feldolgozás alatt nem változott-e a forrás.
        digest = hash_file(evidence_path, with_sha512=expected_sha512 is not None)
        if digest.sha256 != expected_sha256 or (
            expected_sha512 is not None and digest.sha512 != expected_sha512
        ):
            with db.transaction(case.conn):
                case.conn.execute(
                    "UPDATE evidence SET integrity_status = 'INVALID', last_verified_utc = ? "
                    "WHERE evidence_id = ?",
                    (utc_now_iso(), evidence_id),
                )
            raise IntegrityError(
                "evidence_changed_during_processing",
                "A bizonyíték munkapéldánya megváltozott a feldolgozás alatt.",
                {"evidence_id": evidence_id},
            )
        status = "PARTIAL" if issues or any(
            g.reason in INTEGRITY_GAP_REASONS for g in gaps
        ) else "SUCCEEDED"
        os.replace(staging, final_dir)
        db.fsync_directory(final_dir.parent)
        _commit(case, job_id, evidence_id, status, records, gaps, decoded, issues, examiner)
    except (CancelledByUser, KeyboardInterrupt):
        _remove_tree(staging)
        _set_job_status(case, job_id, "CANCELLED", examiner=examiner, action="process_cancelled")
        raise
    except FctError as error:
        _remove_tree(staging)
        _remove_tree(final_dir)
        _set_job_status(case, job_id, "FAILED", examiner=examiner, action="process_failed",
                        error=error)
        raise
    except BaseException:
        # Váratlan hiba: takarítás, a feladat FAILED, a kivétel továbbmegy.
        _remove_tree(staging)
        _remove_tree(final_dir)
        _set_job_status(case, job_id, "FAILED", examiner=examiner, action="process_failed",
                        error=ProcessingError("unexpected_error", "Váratlan feldolgozási hiba."))
        raise

    return FrameJobResult(job_id, status, False, decoded, len(records), tuple(gaps), issues)


def _reuse(case: CaseHandle, job_id: str, status: str, examiner: str) -> FrameJobResult:
    """Egy kész feladat eredményét adja vissza újrafeldolgozás nélkül (auditálva)."""
    count = int(case.conn.execute(
        "SELECT COUNT(*) FROM frames WHERE job_id = ?", (job_id,)
    ).fetchone()[0])
    gap_rows = case.conn.execute(
        "SELECT reason, start_us, end_us, uncertainty FROM gaps WHERE job_id = ? "
        "ORDER BY created_utc, rowid",
        (job_id,),
    ).fetchall()
    gaps = tuple(Gap(r[0], r[1], r[2], str(r[3])) for r in gap_rows)
    with db.transaction(case.conn):
        audit.append_event(case.conn, actor=examiner, action="process_reused", object_id=job_id,
                           details={"status": status})
    return FrameJobResult(job_id, status, True, None, count, gaps, None)


def _decode_and_select(
    evidence_path: Path,
    staging: Path,
    job_id: str,
    config: SelectionConfig,
    stream_index: int | None,
    progress: ProgressCallback | None,
    cancel_check: CancelCheck | None,
) -> tuple[list[FrameRecord], list[Gap], int, int]:
    """Dekódol, kiválaszt és ment; visszaadja a rekordokat, gapeket és számlálókat.

    Memória: egyszerre legfeljebb két teljes képkocka él (az aktuális és a
    legutóbbi ki nem választott „farok”), függetlenül a videó hosszától.
    """
    selector = FrameSelector(config)
    records: list[FrameRecord] = []
    decoded = 0
    # A legutóbbi, ki nem választott képkocka és élessége: ha a felvétel
    # görgetés közben ér véget, a selector.finish() még kérheti a mentését.
    tail: tuple[DecodedFrame, float] | None = None

    def store(frame: DecodedFrame, reason: str, score: float, stream: int) -> None:
        """Elmenti a képkockát PNG-ként, és felveszi a rekordját."""
        frame_id = str(uuid.uuid4())
        stored = write_png(frame.image, staging / f"{frame_id}.png")
        tb = frame.time_base
        records.append(FrameRecord(
            frame_id=frame_id,
            stream_index=stream,
            decode_index=frame.decode_index,
            pts=frame.pts,
            time_base_num=tb.numerator if tb is not None else None,
            time_base_den=tb.denominator if tb is not None else None,
            position_us=frame.position_us,
            width=stored.width,
            height=stored.height,
            rotation_deg=frame.rotation_deg,
            png_relpath=f"{FRAMES_DIR}/{job_id}/{frame_id}.png",
            sha256=stored.sha256,
            selection_reason=reason,
            sharpness=score,
        ))

    monitor = ContinuityMonitor()

    def new_issues(seen: int) -> str | None:
        """A ``seen`` sorszám óta jelzett dekóderhibák rövid leírása."""
        if len(decoder.issues) <= seen:
            return None
        return ",".join(i.kind for i in decoder.issues[seen:])

    with VideoDecoder(evidence_path, stream_index) as decoder:
        seen_issues = 0
        for frame in decoder.frames():
            if cancel_check is not None and cancel_check():
                raise CancelledByUser()
            # Dekódolási szintű folytonosság: hiba, sérült képkocka, CFR-ugrás.
            # Szakadásnál a tartalmi mozgáskövetés is újraindul, mert a két
            # oldal közti eltolás nem hiteles.
            if monitor.frame(frame.position_us, frame.corrupt, new_issues(seen_issues)):
                selector.break_continuity()
            seen_issues = len(decoder.issues)
            decision = selector.observe(frame.image, frame.position_us, corrupt=frame.corrupt)
            if decision.selected:
                store(frame, str(decision.reason), decision.sharpness, decoder.info.stream_index)
                tail = None
            else:
                tail = (frame, decision.sharpness)
            decoded += 1
            if progress is not None:
                progress(decoded, len(records))
        final_reason = selector.finish()
        if final_reason is not None and tail is not None:
            store(tail[0], final_reason, tail[1], decoder.info.stream_index)
        tail = None
        # Záró ellenőrzések: nyitott sérült szakasz, a hurok utáni dekóderhibák
        # (pl. megszakadt olvasás a fájl végén), csonkolás.
        monitor.finish(decoder.info.declared_end_us, config.truncation_tolerance_ms * 1000,
                       new_issues(seen_issues))
        issues = len(decoder.issues)
    return records, merge_gaps(selector.gaps + monitor.gaps), decoded, issues


def _commit(
    case: CaseHandle,
    job_id: str,
    evidence_id: str,
    status: str,
    records: list[FrameRecord],
    gaps: list[Gap],
    decoded: int,
    issues: int,
    examiner: str,
) -> None:
    """A képkockák, gapek és a feladatállapot egy tranzakcióban rögzülnek."""
    with db.transaction(case.conn):
        case.conn.executemany(
            "INSERT INTO frames (frame_id, evidence_id, job_id, stream_index, decode_index, pts, "
            "pts_status, time_base_num, time_base_den, video_position_us, width, height, "
            "rotation_deg, png_relpath, sha256, selection_reason, sharpness_score) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (r.frame_id, evidence_id, job_id, r.stream_index, r.decode_index, r.pts,
                 "present" if r.pts is not None else "missing", r.time_base_num,
                 r.time_base_den, r.position_us, r.width, r.height, r.rotation_deg,
                 r.png_relpath, r.sha256, r.selection_reason, r.sharpness)
                for r in records
            ],
        )
        now = utc_now_iso()
        case.conn.executemany(
            "INSERT INTO gaps (gap_id, evidence_id, job_id, reason, start_us, end_us, uncertainty, "
            "created_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(str(uuid.uuid4()), evidence_id, job_id, g.reason, g.start_us, g.end_us,
              g.uncertainty, now)
             for g in gaps],
        )
        case.conn.execute(
            "UPDATE jobs SET status = ?, finished_utc = ? WHERE job_id = ?",
            (status, now, job_id),
        )
        audit.append_event(
            case.conn, actor=examiner, action="process_complete", object_id=job_id,
            details={"status": status, "evidence_id": evidence_id, "frames_decoded": decoded,
                     "frames_selected": len(records), "gaps": len(gaps),
                     "gap_reasons": sorted({g.reason for g in gaps}), "decode_issues": issues},
        )
