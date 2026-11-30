"""Videó nélküli, kész munkaváltozatú ügy előállítása a review- és exporttesztekhez.

Cél:
    Az M6 egységtesztjeinek gyors, determinisztikus előfeltétele: egy
    bizonyíték, valódi (hash-elt) képkocka-PNG-k és buborék-kivágások,
    megfigyelések, OCR-kísérletek, egy sikeres rekonstrukció üzenetekkel és
    forrásokkal, FTS indexszel, aktív munkaváltozatként – mintha az M2–M5
    lánc futott volna le.

Előfeltételek / korlátok:
    A képek mesterségesek (egyszínű téglalapok); a tartalom tesztszöveg. A
    valódi láncot az integrációs tesztek fedik le (``test_m6_end_to_end``).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field

import numpy as np

from fct_engine.review.carryover import CarryResult, carry_over_and_activate
from fct_engine.review.working_set import reindex_message, set_active
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import crop, write_png

#: A szintetikus képkocka mérete.
FRAME_W, FRAME_H = 360, 800


@dataclass
class SeedMessage:
    """Egy szintetikus üzenet."""

    text: str
    direction: str = "incoming"
    time: str | None = "9:00"
    flags: list[str] = field(default_factory=list)


@dataclass
class Seeded:
    """A létrehozott azonosítók."""

    evidence_id: str
    frame_ids: list[str]
    frames_job_id: str
    layout_job_id: str
    ocr_job_id: str
    recon_job_id: str
    conversation_id: str
    message_ids: list[str]
    observation_ids: list[str]


def _job(case: CaseHandle, evidence_id: str, kind: str, now: str,
         details: dict[str, object] | None = None) -> str:
    """Sikeres feladat rekord + ``process_start`` audit esemény."""
    job_id = str(uuid.uuid4())
    case.conn.execute(
        "INSERT INTO jobs (job_id, case_id, evidence_id, kind, status, pipeline_id, "
        "config_sha256, created_utc, started_utc, finished_utc) VALUES "
        "(?, ?, ?, ?, 'SUCCEEDED', 'test', ?, ?, ?, ?)",
        (job_id, case.case_id, evidence_id, kind, hashlib.sha256(job_id.encode()).hexdigest(),
         now, now, now))
    audit.append_event(case.conn, actor="seed", action="process_start", object_id=job_id,
                       details={"evidence_id": evidence_id, "kind": kind, **(details or {})})
    return job_id


def seed_case(case: CaseHandle, messages: list[SeedMessage]) -> Seeded:
    """Kész munkaváltozat létrehozása (egy szegmens, üzenetenként egy forrás).

    Az üzenetek két képkockán oszlanak el (az első fele az egyiken); minden
    üzenethez egy observation, kivágás és kiválasztott OCR-kísérlet tartozik.
    """
    now = utc_now_iso()
    evidence_id = str(uuid.uuid4())
    frames_dir = case.root / "derived" / "frames" / "seed"
    crops_dir = case.root / "derived" / "crops" / "seed"
    frames_dir.mkdir(parents=True)
    crops_dir.mkdir(parents=True)
    with db.transaction(case.conn):
        case.conn.execute(
            "INSERT INTO evidence (evidence_id, case_id, original_filename, source_path, "
            "stored_relpath, size_bytes, sha256, media_kind, ffprobe_json, imported_utc, "
            "imported_by, engine_version, pipeline_id) VALUES (?, ?, 'minta ő.mp4', 'x', ?, 10, "
            "?, 'video', '{}', ?, 'seed', 'test', 'test')",
            (evidence_id, case.case_id, f"evidence/{evidence_id}.mp4",
             hashlib.sha256(evidence_id.encode()).hexdigest(), now))
        frames_job = _job(case, evidence_id, "frames", now)
        layout_job = _job(case, evidence_id, "layout", now)
        ocr_job = _job(case, evidence_id, "ocr", now)
        frame_ids = []
        images = []
        for index in range(2):
            frame_id = str(uuid.uuid4())
            image = np.full((FRAME_H, FRAME_W, 3), 40 + 60 * index, dtype=np.uint8)
            stored = write_png(image, frames_dir / f"{frame_id}.png")
            case.conn.execute(
                "INSERT INTO frames (frame_id, evidence_id, job_id, stream_index, decode_index, "
                "pts, pts_status, time_base_num, time_base_den, video_position_us, width, "
                "height, png_relpath, sha256, selection_reason) VALUES "
                "(?, ?, ?, 0, ?, ?, 'present', 1, 1000, ?, ?, ?, ?, ?, 'scroll')",
                (frame_id, evidence_id, frames_job, index * 30, index * 1000,
                 index * 1_000_000, FRAME_W, FRAME_H, f"derived/frames/seed/{frame_id}.png",
                 stored.sha256))
            frame_ids.append(frame_id)
            images.append(image)
        recon_job = _job(case, evidence_id, "reconstruct", now,
                         {"frames_job_id": frames_job, "layout_job_id": layout_job,
                          "ocr_job_id": ocr_job})
        conversation_id = str(uuid.uuid4())
        case.conn.execute(
            "INSERT INTO conversations (conversation_id, case_id, evidence_id, segment_index, "
            "layout_profile, job_id) VALUES (?, ?, ?, 0, 'signal-android', ?)",
            (conversation_id, case.case_id, evidence_id, recon_job))
        message_ids, observation_ids = [], []
        half = (len(messages) + 1) // 2
        for order, msg in enumerate(messages):
            frame_index = 0 if order < half else 1
            bbox = (10, 10 + (order % half) * 90, 200, 80)
            obs_id = str(uuid.uuid4())
            stored = write_png(crop(images[frame_index], bbox), crops_dir / f"{obs_id}.png")
            case.conn.execute(
                "INSERT INTO observations (observation_id, frame_id, bbox_x, bbox_y, bbox_width, "
                "bbox_height, crop_relpath, crop_sha256, layout_profile, layout_version, "
                "direction, created_utc, job_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, "
                "'signal-android', '0.2.0', ?, ?, ?)",
                (obs_id, frame_ids[frame_index], *bbox, f"derived/crops/seed/{obs_id}.png",
                 stored.sha256, msg.direction, now, layout_job))
            case.conn.execute(
                "INSERT INTO ocr_attempts (ocr_attempt_id, observation_id, engine, engine_version, "
                "model_sha256, languages, config_json, preprocessing_json, text, confidence, "
                "created_utc, job_id, region_kind, variant, status, selected, flags_json) VALUES "
                "(?, ?, 'tesseract', '5.5.3', 'm', 'hun+eng', '{}', '{}', ?, 90.0, ?, ?, 'body', "
                "'gray_norm', 'ok', 1, '[]')",
                (str(uuid.uuid4()), obs_id, msg.text, now, ocr_job))
            observation_ids.append(obs_id)
        message_ids = _insert_messages(case, conversation_id, recon_job, messages,
                                       observation_ids, now)
        set_active(case.conn, evidence_id, recon_job, now)
    return Seeded(evidence_id, frame_ids, frames_job, layout_job, ocr_job, recon_job,
                  conversation_id, message_ids, observation_ids)


def _insert_messages(case: CaseHandle, conversation_id: str, job_id: str,
                     messages: list[SeedMessage], observation_ids: list[str],
                     now: str) -> list[str]:
    """Rekonstruált üzenetek + források + FTS (a pipeline mintájára)."""
    ids = []
    for order, (msg, obs_id) in enumerate(zip(messages, observation_ids, strict=True)):
        message_id = str(uuid.uuid4())
        status = "needs_review" if msg.flags else "unreviewed"
        case.conn.execute(
            "INSERT INTO messages (message_id, conversation_id, order_index, direction, "
            "text_candidate, review_status, timestamp_raw, timestamp_status, origin, revision, "
            "created_utc, updated_utc, job_id, reconstruction_flags_json, original_order_index) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'reconstructed', 1, ?, ?, ?, ?, ?)",
            (message_id, conversation_id, order, msg.direction, msg.text, status, msg.time,
             "observed" if msg.time else "unknown", now, now, job_id, json.dumps(msg.flags),
             order))
        case.conn.execute("INSERT INTO message_sources (message_id, observation_id, role, "
                          "created_utc) VALUES (?, ?, 'primary', ?)", (message_id, obs_id, now))
        reindex_message(case.conn, message_id)
        ids.append(message_id)
    return ids


def rerun_reconstruction(case: CaseHandle, seeded: Seeded, texts: list[str],
                         examiner: str = "seed") -> tuple[str, list[str], CarryResult]:
    """Új rekonstrukció ugyanazokból a megfigyelésekből (pl. új OCR-futás után).

    Returns:
        (új feladat, új üzenetazonosítók, az átvitel összesítése).
    """
    now = utc_now_iso()
    with db.transaction(case.conn):
        job = _job(case, seeded.evidence_id, "reconstruct", now,
                   {"frames_job_id": seeded.frames_job_id, "layout_job_id": seeded.layout_job_id,
                    "ocr_job_id": seeded.ocr_job_id})
        conversation_id = str(uuid.uuid4())
        case.conn.execute(
            "INSERT INTO conversations (conversation_id, case_id, evidence_id, segment_index, "
            "layout_profile, job_id) VALUES (?, ?, ?, 0, 'signal-android', ?)",
            (conversation_id, case.case_id, seeded.evidence_id, job))
        ids = _insert_messages(case, conversation_id, job,
                               [SeedMessage(t) for t in texts], seeded.observation_ids, now)
        result = carry_over_and_activate(case.conn, seeded.evidence_id, job, examiner, now)
    return job, ids, result


def message(case: CaseHandle, message_id: str) -> dict[str, object]:
    """Egy üzenet sora szótárként."""
    row = case.conn.execute("SELECT * FROM messages WHERE message_id = ?",
                            (message_id,)).fetchone()
    return dict(row)


def check_schema(instance: object, schema: dict[str, object],
                 root: dict[str, object] | None = None, path: str = "$") -> list[str]:
    """Minimális JSON Schema ellenőrző (a contracts/ sémáihoz elegendő részhalmaz).

    Támogatott kulcsszavak: ``type``, ``const``, ``enum``, ``required``,
    ``properties``, ``additionalProperties: false``, ``items``, ``minimum``,
    ``minItems``, ``$ref`` (``#/$defs/...``). Külső függőség nélkül, mert a
    ``jsonschema`` csomag nincs a jóváhagyott függőségek közt.

    Returns:
        A talált eltérések listája (üres, ha megfelel).
    """
    root = root or schema
    errors: list[str] = []
    if "$ref" in schema:
        name = str(schema["$ref"]).removeprefix("#/$defs/")
        return check_schema(instance, root["$defs"][name], root, path)  # type: ignore[index]
    types = schema.get("type")
    if types is not None:
        allowed = types if isinstance(types, list) else [types]
        mapping = {"string": str, "integer": int, "number": (int, float), "boolean": bool,
                   "object": dict, "array": list, "null": type(None)}
        ok = any(isinstance(instance, mapping[t]) and not (t in ("integer", "number")
                                                         and isinstance(instance, bool))
                 for t in allowed)  # type: ignore[arg-type]
        if not ok:
            return [f"{path}: típus {type(instance).__name__}, elvárt {allowed}"]
    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: {instance!r} != {schema['const']!r}")
    if "enum" in schema and instance not in schema["enum"]:  # type: ignore[operator]
        errors.append(f"{path}: {instance!r} nincs az enumban")
    if isinstance(instance, (int, float)) and "minimum" in schema \
            and instance < schema["minimum"]:  # type: ignore[operator]
        errors.append(f"{path}: {instance} < minimum")
    if isinstance(instance, dict):
        for key in schema.get("required", []):  # type: ignore[attr-defined]
            if key not in instance:
                errors.append(f"{path}: hiányzó kulcs {key}")
        props = schema.get("properties", {})
        for key, value in instance.items():
            if key in props:  # type: ignore[operator]
                errors += check_schema(value, props[key], root, f"{path}.{key}")  # type: ignore[index]
            elif schema.get("additionalProperties") is False:
                errors.append(f"{path}: nem várt kulcs {key}")
    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:  # type: ignore[operator]
            errors.append(f"{path}: túl kevés elem")
        if "items" in schema:
            for i, item in enumerate(instance):
                errors += check_schema(item, schema["items"], root, f"{path}[{i}]")  # type: ignore[arg-type]
    return errors
