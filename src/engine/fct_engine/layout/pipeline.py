"""A layout-feladat (M3): képkockák elemzése, buborék-observationök rögzítése.

Cél:
    A képkocka-feladat (M2) által mentett képkockákon a profil layout-
    adapterének futtatása, és az eredmény forrásig visszavezethető
    tárolása (plan.md 5. és 6.3 szakasz):

    - ``frame_layouts``: képkockánként állapot, téma, nézetablak, figyelmeztetések;
    - ``observations``: buborékonként bbox, irány, csonkoltság, kivágott PNG + hash;
    - ``layout_regions``: alrégiók (szövegsor, idézet, lábléc, feladó, reakció,
      csatolmány, avatar) és dátumelválasztók.

Integritás:
    Minden képkocka-PNG hash-ét használat ELŐTT ellenőrizzük: módosított
    képkockán végzett elemzés hamis forrásmegjelölést adna. Eltérésnél a
    feladat FAILED, integritási hibával.

Idempotencia:
    Kulcs: bizonyíték + ``layout`` fajta + pipeline + a layout-beállítás és a
    felhasznált képkocka-feladat lenyomata. Közös életciklus: ``fct_engine.jobs``.

Állapot:
    ``SUCCEEDED``, ha minden képkocka ``supported`` (vagy generikus profilnál
    ``generic``); ``PARTIAL``, ha van ``uncertain`` / ``unsupported`` képkocka –
    ilyenkor a vizsgálónak látnia kell, mely képkockák maradtak elemzés nélkül.

Korlátozások:
    Szöveget nem olvas (OCR: M4); a ``text_raw`` és a ``sender_label_raw``
    üres marad.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from fct_engine.errors import IntegrityError
from fct_engine.jobs import CancelledByUser, begin_job, fail_job
from fct_engine.layout.model import Box, FrameLayout
from fct_engine.profile import Profile
from fct_engine.storage import audit, db
from fct_engine.storage.audit import canonical_json
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import crop, write_png

#: A feladat fajtája.
JOB_KIND = "layout"

#: A buborék-kivágások mappája az ügyön belül.
CROPS_DIR = "derived/crops"

#: Az alrégió-fajták a ``BubbleRegion`` mezőnevei szerint (a szövegsorok külön).
SUBREGION_KINDS = ("quote", "footer", "sender", "reaction", "attachment", "avatar")


@dataclass(frozen=True)
class LayoutJobResult:
    """A layout-feladat eredménye.

    Attributes:
        job_id: A (meglévő vagy új) feladat azonosítója.
        status: Végállapot.
        reused: Kész feladat újrahasznosítása történt-e.
        frames: Elemzett képkockák száma.
        statuses: Képkocka-állapotok darabszáma (pl. ``{"supported": 12}``).
        observations: Rögzített buborék-observationök száma.
    """

    job_id: str
    status: str
    reused: bool
    frames: int
    statuses: dict[str, int] = field(default_factory=dict)
    observations: int = 0

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"schema": "fct.process_layout/1", "job_id": self.job_id, "status": self.status,
                "reused": self.reused, "frames": self.frames, "frame_statuses": self.statuses,
                "observations": self.observations}


@dataclass
class _Pending:
    """A véglegesítésre váró sorok (egy tranzakcióban kerülnek az adatbázisba)."""

    layouts: list[tuple[object, ...]] = field(default_factory=list)
    observations: list[tuple[object, ...]] = field(default_factory=list)
    regions: list[tuple[object, ...]] = field(default_factory=list)
    statuses: Counter[str] = field(default_factory=Counter)


def layout_config_sha256(profile: Profile, frames_job_id: str) -> str:
    """A layout-feladat idempotencia-lenyomata (beállítás + bemeneti képkocka-feladat)."""
    payload = {"layout": profile.layout_sha256, "frames_job_id": frames_job_id}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _read_verified_png(path: Path, expected_sha256: str, frame_id: str) -> np.ndarray:
    """Beolvas egy képkocka-PNG-t, előtte a hash-ét ellenőrizve.

    Raises:
        IntegrityError: Hiányzó vagy módosult képkocka-fájl.
    """
    if not path.is_file():
        raise IntegrityError("frame_png_missing", "Hiányzó képkocka-fájl.", {"frame_id": frame_id})
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise IntegrityError("frame_png_tampered", "A képkocka-fájl hash-e eltér.",
                             {"frame_id": frame_id})
    # Bájtokból dekódolunk: a cv2.imread Windowson nem kezeli az ékezetes útvonalat.
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise IntegrityError("frame_png_unreadable", "A képkocka-fájl nem dekódolható.",
                             {"frame_id": frame_id})
    return np.asarray(image)


def run_layout_job(
    case: CaseHandle,
    evidence_id: str,
    frames_job_id: str,
    *,
    examiner: str,
    profile: Profile,
    resume: bool = False,
    progress: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> LayoutJobResult:
    """Lefuttatja (vagy újrahasznosítja) a layout-feladatot egy képkocka-feladat kimenetén.

    Args:
        case: A megnyitott ügy.
        evidence_id: A bizonyíték.
        frames_job_id: A felhasznált (kész) képkocka-feladat.
        examiner: A vizsgáló azonosítója.
        profile: A feldolgozási profil (adapterrel).
        resume: Befejezetlen korábbi feladat utáni újraindítás.
        progress: Haladásjelző (elemzett képkockák, observationök).
        cancel_check: Megszakítás-ellenőrző.

    Returns:
        A feladat eredménye.
    """
    crops_root = case.root / CROPS_DIR
    start = begin_job(
        case, evidence_id, kind=JOB_KIND,
        config_sha256=layout_config_sha256(profile, frames_job_id), examiner=examiner,
        resume=resume, staging_root=crops_root,
        audit_details={"profile": profile.name, "profile_version": profile.version,
                       "adapter": profile.adapter.name,
                       "adapter_version": profile.adapter.version,
                       "layout": profile.layout_config, "frames_job_id": frames_job_id},
    )
    if start.reused:
        return _reuse(case, start.job_id, start.status)
    job_id = start.job_id
    staging = crops_root / f"{job_id}.part"
    final_dir = crops_root / job_id
    try:
        staging.mkdir(parents=True)
        pending = _analyze_frames(case, frames_job_id, job_id, profile, staging, progress,
                                  cancel_check)
        good = {"supported", "generic"}
        status = "SUCCEEDED" if set(pending.statuses) <= good else "PARTIAL"
        os.replace(staging, final_dir)
        db.fsync_directory(final_dir.parent)
        _commit(case, job_id, evidence_id, status, pending, examiner)
    except BaseException as error:
        fail_job(case, job_id, examiner, error, staging, final_dir)
        raise
    return LayoutJobResult(job_id, status, False, sum(pending.statuses.values()),
                           dict(pending.statuses), len(pending.observations))


def _reuse(case: CaseHandle, job_id: str, status: str) -> LayoutJobResult:
    """Kész layout-feladat összesítése (újrafeldolgozás nélkül)."""
    statuses = Counter({str(r[0]): int(r[1]) for r in case.conn.execute(
        "SELECT status, COUNT(*) FROM frame_layouts WHERE job_id = ? GROUP BY status", (job_id,))})
    count = int(case.conn.execute("SELECT COUNT(*) FROM observations WHERE job_id = ?",
                                  (job_id,)).fetchone()[0])
    return LayoutJobResult(job_id, status, True, sum(statuses.values()), dict(statuses), count)


def _analyze_frames(
    case: CaseHandle,
    frames_job_id: str,
    job_id: str,
    profile: Profile,
    staging: Path,
    progress: Callable[[int, int], None] | None,
    cancel_check: Callable[[], bool] | None,
) -> _Pending:
    """A képkockák elemzése; a PNG-kivágások a staging mappába kerülnek."""
    pending = _Pending()
    rows = case.conn.execute(
        "SELECT frame_id, png_relpath, sha256 FROM frames WHERE job_id = ? ORDER BY decode_index",
        (frames_job_id,),
    ).fetchall()
    adapter = profile.adapter
    now = utc_now_iso()
    for index, row in enumerate(rows, start=1):
        if cancel_check is not None and cancel_check():
            raise CancelledByUser()
        frame_id = str(row["frame_id"])
        image = _read_verified_png(case.root / str(row["png_relpath"]), str(row["sha256"]),
                                   frame_id)
        result: FrameLayout = adapter.analyze(image)
        layout_id = str(uuid.uuid4())
        pending.statuses[result.status] += 1
        vx, vy, vw, vh = result.viewport
        pending.layouts.append((
            layout_id, frame_id, job_id, profile.name, profile.version, adapter.version,
            result.status, result.theme, vx, vy, vw, vh,
            result.header[3] if result.header else None,
            result.composer[1] if result.composer else None,
            len(result.bubbles), json.dumps(list(result.warnings)), now,
        ))
        for seq, box in enumerate(result.date_separators):
            pending.regions.append(_region_row(layout_id, None, "date_separator", seq, box, now))
        for bubble in result.bubbles:
            observation_id = str(uuid.uuid4())
            stored = write_png(crop(image, bubble.bbox), staging / f"{observation_id}.png")
            bx, by, bw, bh = bubble.bbox
            pending.observations.append((
                observation_id, frame_id, bx, by, bw, bh,
                f"{CROPS_DIR}/{job_id}/{observation_id}.png", stored.sha256,
                profile.name, adapter.version, bubble.direction,
                int(bubble.partial_top), int(bubble.partial_bottom), now, job_id,
            ))
            for seq, line in enumerate(bubble.text_lines):
                pending.regions.append(_region_row(layout_id, observation_id, "text_line", seq,
                                                   line, now))
            for kind in SUBREGION_KINDS:
                box = getattr(bubble, kind)
                if box is not None:
                    pending.regions.append(_region_row(layout_id, observation_id, kind, 0, box,
                                                       now))
        if progress is not None:
            progress(index, len(pending.observations))
    return pending


def _region_row(layout_id: str, observation_id: str | None, kind: str, seq: int, box: Box,
                now: str) -> tuple[object, ...]:
    """Egy ``layout_regions`` sor."""
    x, y, w, h = box
    return (str(uuid.uuid4()), layout_id, observation_id, kind, seq, x, y, w, h, now)


def _commit(case: CaseHandle, job_id: str, evidence_id: str, status: str, pending: _Pending,
            examiner: str) -> None:
    """Minden eredmény és a feladatállapot egyetlen tranzakcióban rögzül."""
    with db.transaction(case.conn):
        case.conn.executemany(
            "INSERT INTO frame_layouts (frame_layout_id, frame_id, job_id, profile, "
            "profile_version, adapter_version, status, theme, viewport_x, viewport_y, "
            "viewport_width, viewport_height, header_bottom, composer_top, bubble_count, "
            "warnings_json, created_utc) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            pending.layouts,
        )
        case.conn.executemany(
            "INSERT INTO observations (observation_id, frame_id, bbox_x, bbox_y, bbox_width, "
            "bbox_height, crop_relpath, crop_sha256, layout_profile, layout_version, direction, "
            "is_partial_top, is_partial_bottom, created_utc, job_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            pending.observations,
        )
        case.conn.executemany(
            "INSERT INTO layout_regions (region_id, frame_layout_id, observation_id, kind, seq, "
            "bbox_x, bbox_y, bbox_width, bbox_height, created_utc) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            pending.regions,
        )
        case.conn.execute("UPDATE jobs SET status = ?, finished_utc = ? WHERE job_id = ?",
                          (status, utc_now_iso(), job_id))
        audit.append_event(
            case.conn, actor=examiner, action="process_complete", object_id=job_id,
            details={"kind": JOB_KIND, "status": status, "evidence_id": evidence_id,
                     "frame_statuses": dict(pending.statuses),
                     "observations": len(pending.observations),
                     "regions": len(pending.regions)},
        )

