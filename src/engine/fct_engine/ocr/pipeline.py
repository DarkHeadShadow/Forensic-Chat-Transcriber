"""Az OCR-feladat (M4): a buborék-alrégiók szövegfelismerése, auditálva.

Cél:
    A layout-feladat (M3) observationjeinek alrégióin – törzs (a szövegsorok
    uniója), feladócímke, lábléc, idézet – a profil OCR-beállítása szerinti
    felismerés, minden kísérlet megőrzésével (plan.md 6.4, 14., 15.).

Folyamat:
    1. Motor-ellenőrzés indulás előtt: verzió, nyelvi modellek és (ha a profil
       rögzíti) a modell-lenyomatok. Hiányzó / eltérő modell → a feladat el sem
       indul (strukturált hiba).
    2. Képkockánként: a PNG hash-ének ellenőrzése, majd régiónként a változatok
       futtatása párhuzamosan (``workers``), korlátos sorral (``queue_size``).
    3. Kiválasztás régiónként: azonos motoron belül a legnagyobb átlagos
       bizonyosságú kísérlet (a bizonyosság motorok között nem hasonlítható).
    4. Jelzések: ``empty``, ``low_confidence``, ``uncertain_words``,
       ``pictographs`` (letakart emoji), ``engine_error`` – a review sor (M5)
       ezek alapján dolgozik; a nyers szöveget soha nem javítjuk.
    5. Véglegesítés egy tranzakcióban; a motorhiba nem állítja le a feladatot,
       de az állapota ``PARTIAL`` lesz.

Lábléc-maszkolás (M9):
    A törzs-régió a szövegsorok uniója. Ha a lábléc ebbe esik (WhatsApp: az
    idő az utolsó sor végén áll), a törzs kivágásán a lábléc területét a
    kivágás szélének színével letakarjuk, különben az idő a törzsszövegbe
    kerülne. A letakart területek a ``preprocessing_json``-ban szerepelnek
    (``masked_regions``); a nyers képkocka és a kivágás nem változik.

Korlátozások:
    - Generikus profilban nincs buborék, így nincs OCR-régió (a teljes képes
      OCR későbbi bővítés).
    - Az előfeldolgozott képeket nem tároljuk: determinisztikusan újra
      előállíthatók, lenyomatuk a ``preprocessing_json``-ban.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial

import numpy as np

from fct_engine.errors import FctError, ProcessingError
from fct_engine.jobs import CancelledByUser, begin_job, fail_job
from fct_engine.layout.model import Box
from fct_engine.ocr.config import OcrSettings
from fct_engine.ocr.engine import OcrConfig, OcrEngine
from fct_engine.ocr.preprocess import Prepared, prepare
from fct_engine.storage import audit, db
from fct_engine.storage.audit import canonical_json
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import read_verified_png

#: A feladat fajtája.
JOB_KIND = "ocr"

#: Az OCR-lépés belső verziója (az idempotencia-kulcs része). 2: a
#: dátumelválasztók is felismerésre kerülnek (M5) – a korábbi futás nem
#: hasznosulhat újra csendben, mert abból a dátumszöveg hiányzik. 3: a törzsbe
#: eső lábléc letakarása, a lábléc piktogram-maszkolás nélkül (M9).
OCR_PIPELINE_VERSION = 3


@dataclass(frozen=True)
class OcrJobResult:
    """Az OCR-feladat eredménye."""

    job_id: str
    status: str
    reused: bool
    regions: int
    attempts: int
    flags: dict[str, int] = field(default_factory=dict)
    errors: int = 0

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"schema": "fct.process_ocr/1", "job_id": self.job_id, "status": self.status,
                "reused": self.reused, "regions": self.regions, "attempts": self.attempts,
                "flags": self.flags, "errors": self.errors}


@dataclass(frozen=True)
class _Region:
    """Egy felismerendő régió."""

    observation_id: str
    kind: str
    box: Box
    #: A kivágáson letakarandó területek (képkocka-koordinátában), pl. a
    #: törzsbe eső lábléc (M9).
    masks: tuple[Box, ...] = ()


def _intersects(a: Box, b: Box) -> bool:
    """Két doboz metszi-e egymást (pozitív területen)."""
    return (min(a[0] + a[2], b[0] + b[2]) > max(a[0], b[0])
            and min(a[1] + a[3], b[1] + b[3]) > max(a[1], b[1]))


def _apply_masks(crop: np.ndarray, origin: tuple[int, int],
                 masks: tuple[Box, ...]) -> np.ndarray:
    """A maszkdobozok letakarása a kivágás szélének (medián) színével, másolaton.

    Args:
        crop: A kivágás (nem módosul).
        origin: A kivágás bal felső sarka a képkockán.
        masks: Letakarandó dobozok a képkocka koordinátáiban.

    Returns:
        A letakart másolat.
    """
    out = np.array(crop, copy=True)
    border = np.concatenate([out[0], out[-1], out[:, 0], out[:, -1]])
    fill = np.median(border, axis=0).astype(out.dtype)
    ox, oy = origin
    h, w = out.shape[:2]
    for mx, my, mw, mh in masks:
        # 2 px-es ráhagyás: az élsimított betűszél különben „szövegként” maradna.
        x0, y0 = max(0, mx - ox - 2), max(0, my - oy - 2)
        x1, y1 = min(w, mx - ox + mw + 2), min(h, my - oy + mh + 2)
        if x1 > x0 and y1 > y0:
            out[y0:y1, x0:x1] = fill
    return out


def _union(boxes: list[Box]) -> Box:
    """Dobozok befoglalója."""
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    y1 = max(b[1] + b[3] for b in boxes)
    return (x0, y0, x1 - x0, y1 - y0)


def _expand(box: Box, margin: int, limit: Box) -> Box:
    """A doboz bővítése margóval, a határoló dobozon (buborékon) belül."""
    x, y, w, h = box
    lx, ly, lw, lh = limit
    x0, y0 = max(lx, x - margin), max(ly, y - margin)
    x1, y1 = min(lx + lw, x + w + margin), min(ly + lh, y + h + margin)
    return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def ocr_config_sha256(settings: OcrSettings, models: dict[str, str], version: str,
                      layout_job_id: str) -> str:
    """Az OCR-feladat idempotencia-lenyomata (beállítás + motor + modellek + bemenet)."""
    payload = {"settings": settings.to_dict(), "engine_version": version, "models": models,
               "layout_job_id": layout_job_id, "pipeline_version": OCR_PIPELINE_VERSION}
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def run_ocr_job(
    case: CaseHandle,
    evidence_id: str,
    layout_job_id: str,
    *,
    examiner: str,
    engine: OcrEngine,
    settings: OcrSettings,
    resume: bool = False,
    progress: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> OcrJobResult:
    """Lefuttatja (vagy újrahasznosítja) az OCR-feladatot egy layout-feladat kimenetén.

    Raises:
        InputError / ProcessingError: hiányzó vagy eltérő modell (indulás előtt).
        IntegrityError: módosult képkocka-PNG.
        UsageError: befejezetlen korábbi feladat ``resume`` nélkül.
    """
    info = engine.info(settings.languages)
    model_digest = hashlib.sha256(canonical_json(info.models).encode("utf-8")).hexdigest()
    start = begin_job(
        case, evidence_id, kind=JOB_KIND,
        config_sha256=ocr_config_sha256(settings, info.models, info.version, layout_job_id),
        examiner=examiner, resume=resume, staging_root=case.root / "tmp",
        audit_details={"engine": info.engine, "engine_version": info.version,
                       "models": info.models, "settings": settings.to_dict(),
                       "layout_job_id": layout_job_id},
    )
    if start.reused:
        return _reuse(case, start.job_id, start.status)
    job_id = start.job_id
    try:
        rows, flag_counts, regions, errors = _recognize_all(
            case, layout_job_id, job_id, engine, settings, info.engine, info.version,
            model_digest, info.models, progress, cancel_check)
        separator_rows, separator_errors = _recognize_separators(
            case, layout_job_id, job_id, engine, settings, info.engine, info.version,
            model_digest)
        errors += separator_errors
        status = "PARTIAL" if errors else "SUCCEEDED"
        with db.transaction(case.conn):
            case.conn.executemany(
                "INSERT INTO region_ocr (region_ocr_id, region_id, job_id, engine, "
                "engine_version, model_sha256, variant, preprocessing_json, text, confidence, "
                "status, error_code, created_utc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                separator_rows,
            )
            case.conn.executemany(
                "INSERT INTO ocr_attempts (ocr_attempt_id, observation_id, engine, "
                "engine_version, model_sha256, languages, config_json, preprocessing_json, "
                "text, boxes_json, confidence, duration_ms, created_utc, job_id, region_kind, "
                "region_x, region_y, region_width, region_height, variant, status, error_code, "
                "selected, flags_json) VALUES "
                "(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            case.conn.execute("UPDATE jobs SET status = ?, finished_utc = ? WHERE job_id = ?",
                              (status, utc_now_iso(), job_id))
            audit.append_event(
                case.conn, actor=examiner, action="process_complete", object_id=job_id,
                details={"kind": JOB_KIND, "status": status, "regions": regions,
                         "attempts": len(rows), "flags": dict(flag_counts), "errors": errors},
            )
    except BaseException as error:
        fail_job(case, job_id, examiner, error)
        raise
    return OcrJobResult(job_id, status, False, regions, len(rows), dict(flag_counts), errors)


def _recognize_separators(
    case: CaseHandle, layout_job_id: str, job_id: str, engine: OcrEngine,
    settings: OcrSettings, engine_name: str, engine_version: str, model_digest: str,
) -> tuple[list[tuple[object, ...]], int]:
    """A dátumelválasztók felismerése (egy sor, az első előfeldolgozási változattal).

    A dátumszöveg a rekonstrukcióban a dátumváltás és az időbélyeg-kontextus
    forrása (plan.md 6.5). A régió a képkockán belül, margóval bővítve.

    Returns:
        (``region_ocr`` sorok, hibás kísérletek száma).
    """
    rows: list[tuple[object, ...]] = []
    errors = 0
    now = utc_now_iso()
    variant = settings.variants[0]
    regions = case.conn.execute(
        "SELECT r.region_id, r.bbox_x, r.bbox_y, r.bbox_width, r.bbox_height, fl.frame_id "
        "FROM layout_regions r JOIN frame_layouts fl ON fl.frame_layout_id = r.frame_layout_id "
        "WHERE fl.job_id = ? AND r.kind = 'date_separator' ORDER BY fl.frame_id, r.bbox_y",
        (layout_job_id,),
    ).fetchall()
    cache: dict[str, np.ndarray] = {}
    for region in regions:
        frame_id = region["frame_id"]
        if frame_id not in cache:
            frame = case.conn.execute("SELECT png_relpath, sha256 FROM frames WHERE frame_id = ?",
                                      (frame_id,)).fetchone()
            cache = {frame_id: read_verified_png(case.root / frame["png_relpath"],
                                                 frame["sha256"], frame_id)}
        image = cache[frame_id]
        h, w = image.shape[:2]
        box = _expand((region["bbox_x"], region["bbox_y"], region["bbox_width"],
                       region["bbox_height"]), settings.region_margin_px * 2, (0, 0, w, h))
        x, y, bw, bh = box
        prepared = prepare(np.ascontiguousarray(image[y:y + bh, x:x + bw]), variant)
        preprocessing = canonical_json({"variant": variant, **prepared.params,
                                        "derived_sha256": prepared.derived_sha256,
                                        "region": list(box)})
        try:
            result = engine.recognize(prepared.image, settings.languages,
                                      OcrConfig(7, settings.oem))
        except ProcessingError as error:
            errors += 1
            rows.append((str(uuid.uuid4()), region["region_id"], job_id, engine_name,
                         engine_version, model_digest, variant, preprocessing, None, None,
                         "error", error.code, now))
            continue
        text = result.text.strip()
        rows.append((str(uuid.uuid4()), region["region_id"], job_id, engine_name,
                     engine_version, model_digest, variant, preprocessing, text or None,
                     result.confidence, "ok" if text else "empty", None, now))
    return rows, errors


def _reuse(case: CaseHandle, job_id: str, status: str) -> OcrJobResult:
    """Kész OCR-feladat összesítése."""
    rows = case.conn.execute(
        "SELECT flags_json, selected, status FROM ocr_attempts WHERE job_id = ?", (job_id,)
    ).fetchall()
    flags: Counter[str] = Counter()
    for row in rows:
        if row["selected"] == 1:
            flags.update(json.loads(row["flags_json"] or "[]"))
    regions = sum(1 for r in rows if r["selected"] == 1)
    errors = sum(1 for r in rows if r["status"] == "error")
    return OcrJobResult(job_id, status, True, regions, len(rows), dict(flags), errors)


def _regions(case: CaseHandle, layout_job_id: str) -> dict[str, list[tuple[_Region, Box]]]:
    """Képkockánként a felismerendő régiók (és a buborék, mint határ)."""
    by_frame: dict[str, list[tuple[_Region, Box]]] = {}
    observations = case.conn.execute(
        "SELECT observation_id, frame_id, bbox_x, bbox_y, bbox_width, bbox_height "
        "FROM observations WHERE job_id = ? ORDER BY frame_id, bbox_y", (layout_job_id,)
    ).fetchall()
    for obs in observations:
        bubble: Box = (obs["bbox_x"], obs["bbox_y"], obs["bbox_width"], obs["bbox_height"])
        regions = case.conn.execute(
            "SELECT kind, bbox_x, bbox_y, bbox_width, bbox_height FROM layout_regions "
            "WHERE observation_id = ? ORDER BY kind, seq", (obs["observation_id"],)
        ).fetchall()
        lines = [(r[1], r[2], r[3], r[4]) for r in regions if r[0] == "text_line"]
        footers = [(r[1], r[2], r[3], r[4]) for r in regions if r[0] == "footer"]
        items: list[tuple[_Region, Box]] = []
        if lines:
            body = _union(lines)
            # A törzsbe eső lábléc (soron belüli idő) letakarandó (M9).
            masks = tuple(f for f in footers if _intersects(f, body))
            items.append((_Region(obs["observation_id"], "body", body, masks), bubble))
        for r in regions:
            if r[0] in ("sender", "footer", "quote"):
                items.append((_Region(obs["observation_id"], r[0], (r[1], r[2], r[3], r[4])),
                              bubble))
        by_frame.setdefault(obs["frame_id"], []).extend(items)
    return by_frame


def _recognize_all(
    case: CaseHandle, layout_job_id: str, job_id: str, engine: OcrEngine,
    settings: OcrSettings, engine_name: str, engine_version: str, model_digest: str,
    models: dict[str, str], progress: Callable[[int, int], None] | None,
    cancel_check: Callable[[], bool] | None,
) -> tuple[list[tuple[object, ...]], Counter[str], int, int]:
    """Minden régió felismerése; a beszúrandó sorokat és a számlálókat adja vissza."""
    by_frame = _regions(case, layout_job_id)
    rows: list[tuple[object, ...]] = []
    flag_counts: Counter[str] = Counter()
    errors = 0
    done = 0
    now = utc_now_iso()
    for frame_id, items in by_frame.items():
        frame = case.conn.execute("SELECT png_relpath, sha256 FROM frames WHERE frame_id = ?",
                                  (frame_id,)).fetchone()
        image = read_verified_png(case.root / frame["png_relpath"], frame["sha256"], frame_id)
        tasks: list[tuple[_Region, Box, str]] = []
        for region, bubble in items:
            box = _expand(region.box, settings.region_margin_px, bubble)
            tasks.extend((region, box, v) for v in settings.variants)
        # Korlátos sor: legfeljebb queue_size feladat van egyszerre átadva.
        results: list[tuple[_Region, Box, Prepared, object]] = []
        with ThreadPoolExecutor(max_workers=settings.workers) as pool:
            for start in range(0, len(tasks), settings.queue_size):
                if cancel_check is not None and cancel_check():
                    raise CancelledByUser()
                chunk = tasks[start:start + settings.queue_size]
                results.extend(pool.map(partial(_attempt, engine, settings, image), chunk))
        # Kiválasztás régiónként (azonos motor → a bizonyosság összevethető).
        grouped: dict[tuple[str, str], list[int]] = {}
        for index, (region, _box, _p, _r) in enumerate(results):
            grouped.setdefault((region.observation_id, region.kind), []).append(index)
        selected = {max(idx, key=lambda i: _score(results[i][3])) for idx in grouped.values()}
        for index, (region, box, prepared, outcome) in enumerate(results):
            row, flags, failed = _row(region, box, prepared, outcome, settings, job_id,
                                      engine_name, engine_version, model_digest, models,
                                      index in selected, now)
            rows.append(row)
            errors += int(failed)
            if index in selected:
                flag_counts.update(flags)
        done += len(grouped)
        if progress is not None:
            progress(done, len(rows))
    regions = sum(len(v) for v in by_frame.values())
    return rows, flag_counts, regions, errors


def _attempt(engine: OcrEngine, settings: OcrSettings, image: np.ndarray,
             task: tuple[_Region, Box, str]) -> tuple[_Region, Box, Prepared, object]:
    """Egy kísérlet: kivágás → változat → felismerés (a motorhiba eredményként jön vissza)."""
    region, box, variant = task
    x, y, w, h = box
    crop = np.ascontiguousarray(image[y:y + h, x:x + w])
    if region.masks:
        crop = _apply_masks(crop, (x, y), region.masks)
    # A feladócímke Signalban színes szöveg: a piktogram-maszkolás betűket
    # takarna le (M4 mérés), ezért ott kikapcsoljuk. A láblécben sincs
    # maszkolás (M9): a színes (kék) kézbesítési pipa „piktogramként” letakarva
    # a takarás ráhagyása a mellette álló utolsó számjegyre is rácsúszott
    # („10:56” → „10:5€”); a pipa olvasata az időmintát nem zavarja.
    prepared = prepare(crop, variant, mask_pictographs=region.kind not in ("sender", "footer"))
    config = OcrConfig(page_segmentation=settings.psm[region.kind], engine_mode=settings.oem)
    try:
        outcome: object = engine.recognize(prepared.image, settings.languages, config)
    except ProcessingError as error:
        # Egyedi kísérlet hibája (pl. sérült kép, időtúllépés): rögzítjük és
        # továbblépünk; a feladat PARTIAL lesz. A modell-szintű hibák már az
        # indulás előtt kiderülnek (engine.info).
        outcome = error
    return region, box, prepared, outcome


def _score(outcome: object) -> float:
    """Kiválasztási pontszám: átlagos bizonyosság; hiba / üres eredmény a legrosszabb."""
    confidence = getattr(outcome, "confidence", None)
    return float(confidence) if isinstance(confidence, int | float) else -1.0


def _row(region: _Region, box: Box, prepared: Prepared, outcome: object,
         settings: OcrSettings, job_id: str, engine_name: str, engine_version: str,
         model_digest: str, models: dict[str, str], selected: bool,
         now: str) -> tuple[tuple[object, ...], list[str], bool]:
    """Egy ``ocr_attempts`` sor és a jelzések."""
    x, y, _w, _h = box
    config = {"languages": settings.languages, "psm": settings.psm[region.kind],
              "oem": settings.oem, "models": models}
    preprocessing = {"variant": prepared.variant, **prepared.params,
                     "derived_sha256": prepared.derived_sha256, "scale": prepared.scale}
    if region.masks:
        # A letakart területek (M9): a kísérlet így reprodukálható.
        preprocessing["masked_regions"] = [list(m) for m in region.masks]
    flags: list[str] = []
    if prepared.pictographs:
        flags.append("pictographs")
    pictos = [{"type": "pictograph", "box": [x + b[0], y + b[1], b[2], b[3]]}
              for b in prepared.pictographs]
    row: tuple[object, ...]
    if isinstance(outcome, FctError):
        flags.append("engine_error")
        row = (str(uuid.uuid4()), region.observation_id, engine_name, engine_version,
               model_digest, settings.languages, canonical_json(config),
               canonical_json(preprocessing), None, canonical_json(pictos), None, None, now,
               job_id, region.kind, *box, prepared.variant, "error", outcome.code,
               int(selected), json.dumps(flags))
        return row, flags, True
    words = []
    for word in getattr(outcome, "words", ()):
        cx, cy, cw, ch = prepared.to_crop(word.box)
        uncertain = word.confidence is None or word.confidence < settings.uncertain_word_confidence
        words.append({"text": word.text, "box": [x + cx, y + cy, cw, ch],
                      "confidence": word.confidence, "line": word.line, "uncertain": uncertain})
    text = str(getattr(outcome, "text", ""))
    confidence = getattr(outcome, "confidence", None)
    if not text.strip():
        flags.append("empty")
    elif confidence is not None and confidence < settings.min_confidence:
        flags.append("low_confidence")
    if any(w["uncertain"] for w in words):
        flags.append("uncertain_words")
    status = "ok" if text.strip() else "empty"
    row = (str(uuid.uuid4()), region.observation_id, engine_name, engine_version, model_digest,
           settings.languages, canonical_json(config), canonical_json(preprocessing), text,
           canonical_json(words + pictos), confidence, getattr(outcome, "duration_ms", None),
           now, job_id, region.kind, *box, prepared.variant, status, None, int(selected),
           json.dumps(flags))
    return row, flags, False
