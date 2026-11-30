"""Export-pillanatkép: a kiadandó adatok összegyűjtése konzisztens állapotból.

Cél:
    A plan.md 8. és 15. szakasza szerinti export tartalmának előállítása egy
    olvasási tranzakción belül (SQLite WAL pillanatkép), formátumtól
    függetlenül. A formátumok (:mod:`fct_engine.export.writers`) ebből dolgoznak.

Változatok (``variant``):
    - ``current`` (alapértelmezés): a munkaváltozat, minden üzenet a review-
      státuszával; a kizártak csak kérésre (a manifest megszámolja őket).
    - ``raw``: a nyers rekonstrukció (OCR-szöveg, a review előtti mezőértékek
      és sorrend); kézzel felvett üzenet nélkül.
    - ``approved``: csak a jóváhagyott (``verified``/``corrected``) üzenetek;
      a többit státuszonként megszámolja, és az exportot részlegesnek jelöli.
    - ``comparison``: munkaváltozat + nyers érték egymás mellett, a változott
      mezők listájával.

Forrás minden üzenetnél (plan.md 8.):
    evidence SHA-256, frame ID, PTS + time_base, videópozíció, bbox, kivágás
    (relatív link + SHA-256), képkocka-PNG (relatív link + SHA-256), layout-
    profil és -verzió, az OCR motor/verzió/modell-lenyomat, valamint a
    feldolgozási feladatok (pipeline) azonosítói és konfiguráció-lenyomatai.

Integritás:
    - INVALID státuszú bizonyíték exportja tiltott (plan.md 5.).
    - Minden hivatkozott kivágás és képkocka hash-ét újraszámolja; eltérés
      vagy hiány esetén az export megtagadva (nem adunk ki hamis forráslinket).

Korlátozások:
    A pillanatkép a memóriában épül fel; nagyon nagy ügynél ez a korlát (a
    tipikus felvétel néhány ezer üzenet).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from fct_engine.errors import InputError, IntegrityError
from fct_engine.review.service import original_values
from fct_engine.review.working_set import APPROVED_STATUSES, message_source_ids
from fct_engine.storage.case import CaseHandle

#: A JSON export sémaverziója (contracts/export.schema.json).
EXPORT_SCHEMA_VERSION = 1

#: Választható változatok.
VARIANTS = ("current", "raw", "approved", "comparison")

#: A státuszok magyar megjelenítése (a státusz soha nem csak színnel jelölt).
STATUS_LABELS = {
    "unreviewed": "nem ellenőrzött",
    "needs_review": "ellenőrizendő",
    "verified": "ellenőrzött",
    "corrected": "ellenőrzött, javított",
    "unreadable": "olvashatatlan",
    "excluded": "kizárt",
}

#: A nyers és a munkaváltozat közt összevetett mezők (exportnév → oszlop).
COMPARED_FIELDS = {
    "text": None,  # külön szabály: OCR-szöveg vs. javított szöveg
    "direction": "direction",
    "sender_label": "sender_label",
    "timestamp_raw": "timestamp_raw",
    "timestamp_normalized": "timestamp_normalized",
    "timestamp_status": "timestamp_status",
    "is_partial": "is_partial",
    "attachment_note": "attachment_note",
}

#: Az export jogi jellegére vonatkozó figyelmeztetés (plan.md 8.).
NOTICE = ("Az export a feldolgozás és a kézi review aktuális eredménye; nem automatikusan "
          "hiteles jegyzőkönyv. A nem ellenőrzött üzenetek nem tekinthetők hitelesítettnek.")


@dataclass
class Snapshot:
    """Az export formátumfüggetlen tartalma."""

    variant: str
    case_id: str
    evidence: list[dict[str, object]]
    pipeline: list[dict[str, object]]
    gaps: list[dict[str, object]]
    messages: list[dict[str, object]]
    counts: dict[str, object]
    filters: dict[str, object]
    partial_reasons: list[str] = field(default_factory=list)
    history: list[dict[str, object]] = field(default_factory=list)

    @property
    def is_partial(self) -> bool:
        """Részleges-e az export (feltűnő jelölés kell)."""
        return bool(self.partial_reasons)


def _link(target: Path, output_dir: Path) -> str | None:
    """Relatív link az exportfájl mappájából; eltérő meghajtón ``None``."""
    try:
        return Path(os.path.relpath(target, output_dir)).as_posix()
    except ValueError:
        return None


def _verify_file(case: CaseHandle, relpath: str | None, sha256: str | None, kind: str,
                 object_id: str, cache: dict[str, bool]) -> None:
    """Egy hivatkozott származtatott fájl hash-ellenőrzése (egyszer fájlonként)."""
    if relpath is None or sha256 is None:
        return
    if relpath in cache:
        return
    path = case.root / relpath
    if not path.is_file():
        raise IntegrityError(f"{kind}_missing", "Hiányzó forrásfájl; az export megtagadva.",
                             {"object_id": object_id, "relpath": relpath})
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != sha256:
        raise IntegrityError(f"{kind}_tampered",
                             "Módosult forrásfájl (hash-eltérés); az export megtagadva.",
                             {"object_id": object_id, "relpath": relpath})
    cache[relpath] = True


def _job_inputs(conn: sqlite3.Connection, recon_job_id: str) -> dict[str, str]:
    """A rekonstrukció bemeneti feladatai a ``process_start`` audit eseményből."""
    row = conn.execute("SELECT details_json FROM audit_events WHERE action = 'process_start' "
                       "AND object_id = ? ORDER BY seq LIMIT 1", (recon_job_id,)).fetchone()
    details = json.loads(row[0]) if row is not None else {}
    return {k: str(details[k]) for k in ("frames_job_id", "layout_job_id", "ocr_job_id")
            if details.get(k)}


def _sources(case: CaseHandle, message_id: str, ocr_job_id: str | None, output_dir: Path,
             evidence_sha: dict[str, str], cache: dict[str, bool]) -> list[dict[str, object]]:
    """Egy üzenet forrásai a plan.md 8. szakasza szerinti hivatkozásokkal."""
    result = []
    for observation_id, role, via in message_source_ids(case.conn, message_id):
        row = case.conn.execute(
            "SELECT o.*, f.evidence_id, f.decode_index, f.pts, f.pts_status, f.time_base_num, "
            "f.time_base_den, f.video_position_us, f.png_relpath, f.sha256 AS frame_sha256 "
            "FROM observations o JOIN frames f ON f.frame_id = o.frame_id "
            "WHERE o.observation_id = ?", (observation_id,)).fetchone()
        _verify_file(case, row["crop_relpath"], row["crop_sha256"], "crop", observation_id, cache)
        _verify_file(case, row["png_relpath"], row["frame_sha256"], "frame", row["frame_id"],
                     cache)
        ocr = None
        if ocr_job_id is not None:
            attempt = case.conn.execute(
                "SELECT engine, engine_version, model_sha256, variant, confidence FROM "
                "ocr_attempts WHERE observation_id = ? AND job_id = ? AND region_kind = 'body' "
                "AND selected = 1", (observation_id, ocr_job_id)).fetchone()
            if attempt is not None:
                ocr = {"engine": attempt["engine"], "engine_version": attempt["engine_version"],
                       "model_sha256": attempt["model_sha256"], "variant": attempt["variant"],
                       "confidence": attempt["confidence"]}
        result.append({
            "observation_id": observation_id, "role": role, "relation": via,
            "evidence_id": row["evidence_id"],
            "evidence_sha256": evidence_sha.get(str(row["evidence_id"])),
            "frame_id": row["frame_id"], "decode_index": row["decode_index"],
            "pts": row["pts"], "pts_status": row["pts_status"],
            "time_base": ([row["time_base_num"], row["time_base_den"]]
                          if row["time_base_den"] else None),
            "video_position_us": row["video_position_us"],
            "bbox": {"x": row["bbox_x"], "y": row["bbox_y"], "width": row["bbox_width"],
                     "height": row["bbox_height"]},
            "crop_relpath": row["crop_relpath"], "crop_sha256": row["crop_sha256"],
            "crop_link": (_link(case.root / row["crop_relpath"], output_dir)
                          if row["crop_relpath"] else None),
            "frame_relpath": row["png_relpath"], "frame_sha256": row["frame_sha256"],
            "frame_link": (_link(case.root / row["png_relpath"], output_dir)
                           if row["png_relpath"] else None),
            "layout_profile": row["layout_profile"], "layout_version": row["layout_version"],
            "ocr": ocr,
        })
    return result


def _raw_values(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, object]:
    """A review előtti (rekonstrukciós) mezőértékek."""
    originals = original_values(conn, row["message_id"])
    raw: dict[str, object] = {"text": row["text_candidate"],
                              "order_index": row["original_order_index"]}
    for name, column in COMPARED_FIELDS.items():
        if column is not None:
            raw[name] = originals.get(column, row[column])
    raw["review_status"] = originals.get("review_status", row["review_status"])
    return raw


def build_snapshot(case: CaseHandle, *, variant: str, output_dir: Path,
                   evidence_ids: list[str] | None = None, include_excluded: bool = False,
                   with_history: bool = False) -> Snapshot:
    """Az export tartalmának összegyűjtése egy olvasási tranzakcióban.

    Args:
        case: A megnyitott ügy.
        variant: A változat (``VARIANTS``).
        output_dir: Az exportfájl mappája (a relatív linkekhez).
        evidence_ids: Csak ezek a bizonyítékok (``None``: az ügy összes bizonyítéka).
        include_excluded: A kizárt üzenetek is kerüljenek bele (jelölve).
        with_history: A kiadott üzenetek review-előzményei is.

    Returns:
        A pillanatkép.

    Raises:
        InputError: Ismeretlen változat vagy bizonyíték.
        IntegrityError: INVALID bizonyíték, módosult/hiányzó forrásfájl.
    """
    if variant not in VARIANTS:
        raise InputError("invalid_variant", "Ismeretlen exportváltozat.",
                         {"variant": variant, "allowed": list(VARIANTS)})
    conn = case.conn
    conn.execute("BEGIN")  # olvasási tranzakció: konzisztens pillanatkép (WAL)
    try:
        return _build(case, variant, output_dir, evidence_ids, include_excluded, with_history)
    finally:
        conn.execute("COMMIT")


def _build(case: CaseHandle, variant: str, output_dir: Path, evidence_ids: list[str] | None,
           include_excluded: bool, with_history: bool) -> Snapshot:
    """A :func:`build_snapshot` törzse (nyitott olvasási tranzakcióban)."""
    conn = case.conn
    rows = conn.execute("SELECT * FROM evidence WHERE case_id = ? ORDER BY imported_utc, "
                        "evidence_id", (case.case_id,)).fetchall()
    if evidence_ids is not None:
        known = {r["evidence_id"] for r in rows}
        unknown = [e for e in evidence_ids if e not in known]
        if unknown:
            raise InputError("evidence_not_found", "Nincs ilyen bizonyíték az ügyben.",
                             {"evidence_ids": unknown})
        rows = [r for r in rows if r["evidence_id"] in evidence_ids]
    invalid = [r["evidence_id"] for r in rows if r["integrity_status"] != "VALID"]
    if invalid:
        raise IntegrityError("evidence_invalid",
                             "INVALID integritású bizonyíték nem exportálható.",
                             {"evidence_ids": invalid})
    evidence = [{"evidence_id": r["evidence_id"], "original_filename": r["original_filename"],
                 "sha256": r["sha256"], "sha512": r["sha512"], "size_bytes": r["size_bytes"],
                 "media_kind": r["media_kind"], "integrity_status": r["integrity_status"],
                 "last_verified_utc": r["last_verified_utc"], "imported_utc": r["imported_utc"]}
                for r in rows]
    evidence_sha = {str(r["evidence_id"]): str(r["sha256"]) for r in rows}
    partial: list[str] = []
    pipeline: list[dict[str, object]] = []
    gaps: list[dict[str, object]] = []
    messages: list[dict[str, object]] = []
    history: list[dict[str, object]] = []
    status_total: Counter[str] = Counter()
    omitted: Counter[str] = Counter()
    cache: dict[str, bool] = {}
    for ev in rows:
        active = conn.execute("SELECT job_id FROM active_reconstruction WHERE evidence_id = ?",
                              (ev["evidence_id"],)).fetchone()
        if active is None:
            partial.append(f"no_reconstruction:{ev['evidence_id']}")
            continue
        recon_job = str(active[0])
        inputs = _job_inputs(conn, recon_job)
        for job_id in [*inputs.values(), recon_job]:
            job = conn.execute("SELECT job_id, kind, status, pipeline_id, config_sha256, "
                               "model_sha256, finished_utc FROM jobs WHERE job_id = ?",
                               (job_id,)).fetchone()
            if job is not None:
                pipeline.append({**dict(job), "evidence_id": ev["evidence_id"]})
        frames_job = inputs.get("frames_job_id")
        for gap in conn.execute(
                "SELECT gap_id, reason, start_us, end_us, uncertainty, job_id FROM gaps WHERE "
                "evidence_id = ? AND job_id IN (?, ?) ORDER BY start_us",
                (ev["evidence_id"], frames_job, recon_job)):
            gaps.append({**dict(gap), "evidence_id": ev["evidence_id"]})
            if gap["job_id"] == frames_job:
                reason = f"coverage_gap:{ev['evidence_id']}"
                if reason not in partial:
                    partial.append(reason)
        for row in conn.execute(
                "SELECT m.*, c.segment_index FROM messages m JOIN conversations c "
                "ON c.conversation_id = m.conversation_id WHERE c.job_id = ? "
                "ORDER BY c.segment_index, m.order_index", (recon_job,)).fetchall():
            status = str(row["review_status"])
            status_total[status] += 1
            if variant == "raw":
                if row["origin"] != "reconstructed":
                    omitted["manual"] += 1
                    continue
            elif variant == "approved":
                if status not in APPROVED_STATUSES:
                    omitted[status] += 1
                    continue
            elif status == "excluded" and not include_excluded:
                omitted["excluded"] += 1
                continue
            messages.append(_record(case, row, variant, ev, inputs.get("ocr_job_id"),
                                    output_dir, evidence_sha, cache))
            if with_history:
                history.extend(_history(conn, str(row["message_id"])))
    if variant == "raw":
        messages.sort(key=lambda m: (str(m["evidence_id"]), int(str(m["segment_index"])),
                                     int(str(m["order_index"]))))
    if variant == "approved" and any(omitted.values()):
        partial.append("variant_filter:approved_only")
    counts: dict[str, object] = {
        "messages_total": sum(status_total.values()), "messages_exported": len(messages),
        "by_status": dict(sorted(status_total.items())),
        "omitted": dict(sorted(omitted.items())),
        "exported_verified": sum(1 for m in messages if m["verified"]),
        "exported_unverified": sum(1 for m in messages if not m["verified"]),
    }
    filters = {"variant": variant, "include_excluded": include_excluded,
               "evidence_ids": evidence_ids, "with_history": with_history}
    return Snapshot(variant, case.case_id, evidence, pipeline, gaps, messages, counts, filters,
                    partial, history)


def _record(case: CaseHandle, row: sqlite3.Row, variant: str, ev: sqlite3.Row,
            ocr_job_id: str | None, output_dir: Path, evidence_sha: dict[str, str],
            cache: dict[str, bool]) -> dict[str, object]:
    """Egy üzenet exportrekordja a változat szerint."""
    status = str(row["review_status"])
    raw = _raw_values(case.conn, row) if row["origin"] == "reconstructed" else None
    if variant == "raw" and raw is not None:
        text, text_source = raw["text"], "ocr"
        values = {name: raw[name] for name in COMPARED_FIELDS if name != "text"}
        order = raw["order_index"]
    else:
        if row["text_verified"] is not None:
            text, text_source = row["text_verified"], "review"
        else:
            text, text_source = row["text_candidate"], "ocr" if row["text_candidate"] else "none"
        values = {name: row[column] for name, column in COMPARED_FIELDS.items()
                  if column is not None}
        order = row["order_index"]
    record: dict[str, object] = {
        "message_id": row["message_id"], "evidence_id": ev["evidence_id"],
        "conversation_id": row["conversation_id"], "segment_index": row["segment_index"],
        "order_index": order, "origin": row["origin"], "review_status": status,
        "status_label": STATUS_LABELS.get(status, status),
        "verified": status in APPROVED_STATUSES, "text": text, "text_source": text_source,
        **values, "is_partial": bool(values["is_partial"]),
        "flags": json.loads(row["reconstruction_flags_json"] or "[]"),
        "revision": row["revision"], "merged_into_message_id": row["merged_into_message_id"],
        "split_from_message_id": row["split_from_message_id"],
        "carried_from_message_id": row["carried_from_message_id"],
        "sources": _sources(case, str(row["message_id"]), ocr_job_id, output_dir, evidence_sha,
                            cache),
    }
    if variant == "comparison":
        raw_view = raw or {"text": None, "order_index": None,
                           **{name: None for name in COMPARED_FIELDS if name != "text"}}
        raw_view = {**raw_view, "is_partial": (bool(raw_view["is_partial"])
                                               if raw_view.get("is_partial") is not None
                                               else None)}
        raw_record = {k: v for k, v in raw_view.items() if k != "review_status"}
        record["raw"] = raw_record
        changed = {name for name in COMPARED_FIELDS
                   if raw is None or record.get(name) != raw_record.get(name)}
        # A sorrend akkor változott, ha ezt az üzenetet sorolták át (vagy kézi
        # üzenet); a többiek indexének eltolódása nem az ő változásuk.
        if raw is None or case.conn.execute(
                "SELECT 1 FROM review_events WHERE message_id = ? AND event_type = 'reorder' "
                "LIMIT 1", (row["message_id"],)).fetchone() is not None:
            changed.add("order_index")
        record["changed_fields"] = sorted(changed)
    return record


def _history(conn: sqlite3.Connection, message_id: str) -> list[dict[str, object]]:
    """Egy üzenet review-előzménye (külön exportálható – plan.md 15.)."""
    return [
        {"review_event_id": r["review_event_id"], "message_id": message_id,
         "event_type": r["event_type"], "field": r["field"],
         "old_value": json.loads(r["old_value_json"]) if r["old_value_json"] else None,
         "new_value": json.loads(r["new_value_json"]) if r["new_value_json"] else None,
         "reason": r["reason"], "examiner": r["examiner"], "created_utc": r["created_utc"],
         "source_frame_id": r["source_frame_id"],
         "source_observation_id": r["source_observation_id"],
         "revision_before": r["revision_before"], "revision_after": r["revision_after"]}
        for r in conn.execute("SELECT * FROM review_events WHERE message_id = ? "
                              "ORDER BY revision_before, created_utc", (message_id,))]
