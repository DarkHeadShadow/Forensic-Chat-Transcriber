"""AI-javaslatok előállítása és vizsgálói elbírálása (M10).

Cél:
    A plan.md M10 szakasza: „Az AI által előállított szöveg csak elkülönített
    javaslat lehet, forrással, modellverzióval és review státusszal.”

Folyamat:
    1. ``generate_suggestions``: a munkaváltozat üzeneteihez a modell a forrás
       törzsrégióját (a hagyományos OCR által is olvasott kivágást, a lábléc
       letakarásával) felolvassa. Az eredmény az ``ai_suggestions`` táblába
       kerül (append-only); a ``messages`` tábla NEM változik.
    2. ``accept_suggestion``: a vizsgáló átveszi a (szükség esetén
       szerkesztett) javaslatot. Ez egy szokásos review „update” esemény a
       ``text_verified`` mezőre (mentés, nem jóváhagyás: a státusz
       ``needs_review`` lesz), és egy ``accepted`` döntés – egy tranzakcióban.
    3. ``reject_suggestion``: ``rejected`` döntés, semmi más nem változik.

Forenzikai döntések:
    - A javaslat bemenete a képkockából hash-ellenőrzötten olvasott régió; a
      modellnek átadott PNG lenyomata rögzül, így a bemenet ellenőrizhető.
    - A forrás a nem csonkolt nézetek közül a legnagyobb törzsrégió (a
      legtöbb látható szöveg); csonkolt nézet csak akkor, ha nincs más.
    - Az audit naplóba chat tartalom nem kerül: a futásról csak a modell
      lenyomata, a prompt lenyomata és a darabszámok.
    - AI nélkül (a modul használata nélkül) a hagyományos pipeline és minden
      export változatlan; az export a javaslatokat nem tartalmazza, csak az
      elfogadással a javított szövegbe került, review eseménnyel jelölt szöveget.

Korlátozások:
    - Egy üzenethez üzenetenként egy forrásnézetet olvastatunk fel (a CPU-s
      futásidő miatt); a többi nézet a hagyományos OCR-ben megmarad.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from fct_engine.ai.guards import assess
from fct_engine.ai.minicpm import (
    ENGINE_NAME,
    PROMPT,
    MiniCpmOcrEngine,
    params_json,
    prompt_sha256,
)
from fct_engine.errors import FctError, InputError
from fct_engine.layout.model import Box
from fct_engine.ocr.pipeline import _apply_masks
from fct_engine.review.service import update_in_transaction
from fct_engine.review.working_set import CURRENT_FROM, load_current_message
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso
from fct_engine.video.frame_store import encode_png, read_verified_png

#: Haladásjelző visszahívás: (kész, összes).
Progress = Callable[[int, int], None]

#: A javaslat státuszai a döntések alapján.
PENDING = "pending"


@dataclass(frozen=True)
class SuggestionRun:
    """Egy javaslatkészítő futás összesítése (chat tartalom nélkül).

    Attributes:
        run_id: A futás azonosítója.
        model: A modell neve.
        model_digest: A modell lenyomata.
        created: Létrehozott javaslatok száma.
        different: Ebből a munkaváltozattól eltérő.
        flagged: Ebből gyanújelzéssel.
        errors: Hibás kísérletek száma.
        skipped: Kihagyott üzenetek (pl. nincs olvasható forrás).
    """

    run_id: str
    model: str
    model_digest: str
    created: int
    different: int
    flagged: int
    errors: int
    skipped: int

    def to_dict(self) -> dict[str, object]:
        """JSON-kompatibilis alak."""
        return dict(self.__dict__)


def _normalize(text: str | None) -> str:
    """Összevetéshez: NFC, egységes szóközök (a sortörés is szóköz)."""
    return " ".join(unicodedata.normalize("NFC", text or "").split())


def _source(conn: sqlite3.Connection, message_id: str) -> sqlite3.Row | None:
    """A felolvastatandó forrásnézet és törzsrégiója.

    A saját forráskapcsolatok közül a nem csonkolt nézetet részesítjük
    előnyben, azon belül a legnagyobb törzsrégiót. A régió a hagyományos OCR
    kiválasztott törzs-kísérletéből jön (a lábléc-maszkkal együtt); ha nincs
    ilyen (pl. kézzel felvett forrás), az observation teljes befoglalója.
    """
    row: sqlite3.Row | None = conn.execute(
        "SELECT o.observation_id, o.frame_id, f.png_relpath, f.sha256 AS frame_sha256, "
        "COALESCE(a.region_x, o.bbox_x) AS x, COALESCE(a.region_y, o.bbox_y) AS y, "
        "COALESCE(a.region_width, o.bbox_width) AS w, "
        "COALESCE(a.region_height, o.bbox_height) AS h, a.preprocessing_json "
        "FROM message_sources s JOIN observations o ON o.observation_id = s.observation_id "
        "JOIN frames f ON f.frame_id = o.frame_id "
        "LEFT JOIN ocr_attempts a ON a.ocr_attempt_id = ("
        "  SELECT a2.ocr_attempt_id FROM ocr_attempts a2 WHERE a2.observation_id = "
        "  o.observation_id AND a2.region_kind = 'body' AND a2.selected = 1 "
        "  ORDER BY a2.created_utc DESC LIMIT 1) "
        "WHERE s.message_id = ? AND f.png_relpath IS NOT NULL "
        "ORDER BY (o.is_partial_top + o.is_partial_bottom) ASC, "
        "COALESCE(a.region_width, o.bbox_width) * COALESCE(a.region_height, o.bbox_height) "
        "DESC, o.observation_id LIMIT 1", (message_id,)).fetchone()
    return row


def _region_image(case: CaseHandle, source: sqlite3.Row,
                  cache: dict[str, np.ndarray]) -> np.ndarray:
    """A törzsrégió képe a hash-ellenőrzött képkockából, a maszkok alkalmazásával."""
    frame_id = str(source["frame_id"])
    if frame_id not in cache:
        cache.clear()  # egyszerre egy képkocka a memóriában
        cache[frame_id] = read_verified_png(case.root / str(source["png_relpath"]),
                                            str(source["frame_sha256"]), frame_id)
    frame = cache[frame_id]
    x, y, w, h = (int(source[k]) for k in ("x", "y", "w", "h"))
    region = np.ascontiguousarray(frame[y:y + h, x:x + w])
    masks: tuple[Box, ...] = ()
    if source["preprocessing_json"]:
        raw = json.loads(str(source["preprocessing_json"])).get("masked_regions") or []
        masks = tuple((int(m[0]), int(m[1]), int(m[2]), int(m[3])) for m in raw)
    if masks:
        # Ugyanaz a lábléc-takarás, mint a hagyományos OCR-nél (az idő ne
        # keveredjen a törzsszövegbe), így a két motor ugyanazt a területet látja.
        region = _apply_masks(region, (x, y), masks)
    return region


def _targets(conn: sqlite3.Connection, evidence_id: str | None,
             message_ids: Sequence[str] | None) -> list[sqlite3.Row]:
    """A munkaváltozat nem kizárt üzenetei (szűrve), sorrendben."""
    sql = (f"SELECT m.message_id, m.text_candidate, m.text_verified {CURRENT_FROM} "  # noqa: S608
           "WHERE m.review_status != 'excluded'")
    params: list[object] = []
    if evidence_id is not None:
        sql += " AND c.evidence_id = ?"
        params.append(evidence_id)
    if message_ids:
        sql += f" AND m.message_id IN ({', '.join('?' for _ in message_ids)})"
        params.extend(message_ids)
    sql += " ORDER BY c.evidence_id, c.segment_index, m.order_index"
    rows = list(conn.execute(sql, params))
    if message_ids:
        found = {str(r["message_id"]) for r in rows}
        missing = [m for m in message_ids if m not in found]
        if missing:
            raise InputError("message_not_current",
                             "Az üzenet nincs a munkaváltozatban (vagy kizárt).",
                             {"message_ids": missing})
    return rows


def generate_suggestions(case: CaseHandle, engine: MiniCpmOcrEngine, *, examiner: str,
                         evidence_id: str | None = None,
                         message_ids: Sequence[str] | None = None,
                         progress: Progress | None = None,
                         cancelled: Callable[[], bool] | None = None) -> SuggestionRun:
    """AI-javaslatok készítése a munkaváltozat üzeneteihez.

    Args:
        case: A megnyitott ügy.
        engine: A (helyi) AI OCR adapter.
        examiner: A futtató vizsgáló.
        evidence_id: Szűrés bizonyítékra.
        message_ids: Szűrés üzenetekre.
        progress: Haladásjelző.
        cancelled: Megszakítás-lekérdező; igaz esetén a futás a következő
            üzenet előtt leáll (a kész javaslatok megmaradnak).

    Returns:
        A futás összesítése.

    Raises:
        ProcessingError: A helyi futtató nem érhető el (a futás el sem indul).
        InputError: A modell nincs a futtatón; ismeretlen üzenet.
    """
    # A modell azonosítása a futás ELŐTT: elérhetetlen futtatónál vagy
    # hiányzó modellnél semmi nem íródik az ügybe.
    info = engine.info()
    model = engine.settings.model
    digest = info.models[model]
    targets = _targets(case.conn, evidence_id, message_ids)
    run_id = str(uuid.uuid4())
    params = params_json(engine.settings)
    prompt_hash = prompt_sha256()
    with db.transaction(case.conn):
        audit.append_event(case.conn, actor=examiner, action="ai_suggest_started",
                           object_id=run_id,
                           details={"engine": ENGINE_NAME, "runtime": info.version,
                                    "model": model, "model_digest": digest,
                                    "prompt_sha256": prompt_hash, "params": json.loads(params),
                                    "messages": len(targets)})
    created = different = flagged = errors = skipped = 0
    cache: dict[str, np.ndarray] = {}
    for done, target in enumerate(targets, start=1):
        if cancelled is not None and cancelled():
            break
        message_id = str(target["message_id"])
        source = _source(case.conn, message_id)
        if source is None:
            skipped += 1
            continue
        baseline = target["text_verified"] if target["text_verified"] is not None \
            else target["text_candidate"]
        image = _region_image(case, source, cache)
        text: str | None = None
        error_code: str | None = None
        duration: int | None = None
        input_hash = ""
        try:
            output = engine.suggest(image)
            text, duration, input_hash = output.text, output.duration_ms, output.input_sha256
            flags = assess(output.text, truncated=output.truncated, prompt=PROMPT,
                           baseline_text=baseline)
        except FctError as error:
            # Egy kivágás hibája (pl. időtúllépés) nem állítja le a futást; a
            # hiba is javaslatsorként rögzül (status = error), hogy látható legyen.
            error_code, flags = error.code, []
            input_hash = hashlib.sha256(encode_png(image)).hexdigest()
        if error_code is not None:
            status, comparison = "error", "error"
            errors += 1
        else:
            status = "ok" if text else "empty"
            comparison = "same" if _normalize(text) == _normalize(baseline) else "different"
            different += int(comparison == "different")
            flagged += int(bool(flags))
        with db.transaction(case.conn):
            case.conn.execute(
                "INSERT INTO ai_suggestions (suggestion_id, run_id, message_id, observation_id, "
                "input_sha256, region_x, region_y, region_width, region_height, engine, "
                "runtime_version, model_name, model_digest, prompt_sha256, params_json, text, "
                "comparison, flags_json, status, error_code, duration_ms, examiner, created_utc) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), run_id, message_id, source["observation_id"], input_hash,
                 int(source["x"]), int(source["y"]), int(source["w"]), int(source["h"]),
                 ENGINE_NAME, info.version, model, digest, prompt_hash, params, text,
                 comparison, json.dumps(flags), status, error_code, duration, examiner,
                 utc_now_iso()))
        created += 1
        if progress is not None:
            progress(done, len(targets))
    result = SuggestionRun(run_id, model, digest, created, different, flagged, errors, skipped)
    with db.transaction(case.conn):
        audit.append_event(case.conn, actor=examiner, action="ai_suggest_finished",
                           object_id=run_id, details=result.to_dict())
    return result


def _latest_decision(conn: sqlite3.Connection, suggestion_id: str) -> sqlite3.Row | None:
    """A javaslat legutóbbi döntése (vagy ``None``)."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM ai_suggestion_decisions WHERE suggestion_id = ? "
        "ORDER BY created_utc DESC, rowid DESC LIMIT 1", (suggestion_id,)).fetchone()
    return row


def list_suggestions(case: CaseHandle, *, message_id: str | None = None,
                     evidence_id: str | None = None,
                     status: str | None = None) -> list[dict[str, object]]:
    """A javaslatok a döntési állapotukkal (csak olvas).

    Args:
        case: A megnyitott ügy.
        message_id: Szűrés üzenetre.
        evidence_id: Szűrés bizonyítékra.
        status: Szűrés döntési állapotra (``pending``, ``accepted``, ``rejected``).

    Returns:
        Javaslatonként: azonosítók, modell, lenyomatok, szöveg, jelzések,
        összevetés, döntési állapot; a legújabb elöl.
    """
    sql = ("SELECT s.*, c.evidence_id AS evidence_id, "
           "(SELECT d.decision FROM ai_suggestion_decisions d WHERE d.suggestion_id = "
           "s.suggestion_id ORDER BY d.created_utc DESC, d.rowid DESC LIMIT 1) AS decision "
           "FROM ai_suggestions s JOIN messages m ON m.message_id = s.message_id "
           "JOIN conversations c ON c.conversation_id = m.conversation_id WHERE 1 = 1")
    params: list[object] = []
    if message_id is not None:
        sql += " AND s.message_id = ?"
        params.append(message_id)
    if evidence_id is not None:
        sql += " AND c.evidence_id = ?"
        params.append(evidence_id)
    sql += " ORDER BY s.created_utc DESC, s.rowid DESC"
    out: list[dict[str, object]] = []
    for r in case.conn.execute(sql, params):
        decision = r["decision"] or PENDING
        if status is not None and decision != status:
            continue
        out.append({
            "suggestion_id": r["suggestion_id"], "run_id": r["run_id"],
            "message_id": r["message_id"], "evidence_id": r["evidence_id"],
            "observation_id": r["observation_id"], "input_sha256": r["input_sha256"],
            "region": [r["region_x"], r["region_y"], r["region_width"], r["region_height"]],
            "engine": r["engine"], "runtime_version": r["runtime_version"],
            "model": r["model_name"], "model_digest": r["model_digest"],
            "prompt_sha256": r["prompt_sha256"], "params": json.loads(r["params_json"]),
            "text": r["text"], "comparison": r["comparison"],
            "flags": json.loads(r["flags_json"]), "status": r["status"],
            "error_code": r["error_code"], "duration_ms": r["duration_ms"],
            "examiner": r["examiner"], "created_utc": r["created_utc"],
            "decision": decision,
        })
    return out


def _load_pending(conn: sqlite3.Connection, suggestion_id: str) -> sqlite3.Row:
    """Egy még el nem bírált javaslat (különben hiba)."""
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM ai_suggestions WHERE suggestion_id = ?", (suggestion_id,)).fetchone()
    if row is None:
        raise InputError("ai_suggestion_not_found", "Nincs ilyen AI-javaslat.",
                         {"suggestion_id": suggestion_id})
    decided = _latest_decision(conn, suggestion_id)
    if decided is not None:
        # Egy javaslatról egyszer döntünk; a döntés visszafordítása a szokásos
        # review-eszközökkel (revert) történik, nem a javaslat újrabírálásával.
        raise InputError("ai_suggestion_decided", "Erről a javaslatról már döntöttek.",
                         {"suggestion_id": suggestion_id, "decision": decided["decision"]})
    return row


def _require_reason(reason: str | None) -> str:
    """Kötelező indoklás (üres szöveg nem fogadható el)."""
    if reason is None or not reason.strip():
        raise InputError("reason_required", "Az AI-javaslatról szóló döntéshez indoklás kell.")
    return reason.strip()


def accept_suggestion(case: CaseHandle, suggestion_id: str, *, expected_revision: int,
                      reason: str | None, examiner: str,
                      text: str | None = None) -> dict[str, object]:
    """Javaslat átvétele a javított szövegbe (review „update” + döntés, egy tranzakcióban).

    Args:
        case: A megnyitott ügy.
        suggestion_id: A javaslat.
        expected_revision: Az üzenet látott revíziója.
        reason: Indoklás (kötelező).
        examiner: Vizsgálóazonosító.
        text: A vizsgáló által szerkesztett szöveg; ``None`` esetén a javaslat
            szövege változatlanul.

    Returns:
        Az üzenet új revíziója, a review esemény és a döntés azonosítója.

    Raises:
        InputError: Ismeretlen vagy már elbírált javaslat, hibás/üres javaslat,
            hiányzó indoklás, elavult revízió, változatlan szöveg.
    """
    reason = _require_reason(reason)
    now = utc_now_iso()
    with db.transaction(case.conn):
        row = _load_pending(case.conn, suggestion_id)
        if row["status"] != "ok" or not row["text"]:
            raise InputError("ai_suggestion_unusable",
                             "Hibás vagy üres javaslat nem vehető át.",
                             {"suggestion_id": suggestion_id, "status": row["status"]})
        # A javaslat üzenete a munkaváltozatban kell legyen (régi rekonstrukció
        # javaslata nem írhat az aktuálisba).
        load_current_message(case.conn, str(row["message_id"]))
        value = str(row["text"]) if text is None else text
        if not value.strip():
            raise InputError("empty_text", "Az átvett szöveg nem lehet üres.")
        edited = text is not None and text != row["text"]
        revision, event_id = update_in_transaction(
            case.conn, str(row["message_id"]), field_name="text", new_value=value,
            expected_revision=expected_revision,
            # Az indoklásban jelöljük az AI-eredetet: a review előzményben és
            # az exportban így látszik, hogy a szöveg AI-javaslatból származik.
            reason=f"AI-javaslat átvétele ({row['model_name']}, {suggestion_id}"
                   f"{', szerkesztve' if edited else ''}): {reason}",
            examiner=examiner, source_observation_id=str(row["observation_id"]),
            audit_extra={"ai_suggestion_id": suggestion_id, "ai_edited": edited})
        decision_id = str(uuid.uuid4())
        case.conn.execute(
            "INSERT INTO ai_suggestion_decisions (decision_id, suggestion_id, decision, "
            "review_event_id, edited, reason, examiner, created_utc) "
            "VALUES (?, ?, 'accepted', ?, ?, ?, ?, ?)",
            (decision_id, suggestion_id, event_id, int(edited), reason, examiner, now))
        audit.append_event(case.conn, actor=examiner, action="ai_suggestion_accepted",
                           object_id=suggestion_id,
                           details={"message_id": row["message_id"], "review_event_id": event_id,
                                    "decision_id": decision_id, "edited": edited,
                                    "model_digest": row["model_digest"]})
    return {"suggestion_id": suggestion_id, "message_id": row["message_id"],
            "revision": revision, "review_event_id": event_id, "decision_id": decision_id,
            "edited": edited}


def reject_suggestion(case: CaseHandle, suggestion_id: str, *, reason: str | None,
                      examiner: str) -> dict[str, object]:
    """Javaslat elutasítása (az üzenet nem változik).

    Raises:
        InputError: Ismeretlen vagy már elbírált javaslat, hiányzó indoklás.
    """
    reason = _require_reason(reason)
    now = utc_now_iso()
    with db.transaction(case.conn):
        row = _load_pending(case.conn, suggestion_id)
        decision_id = str(uuid.uuid4())
        case.conn.execute(
            "INSERT INTO ai_suggestion_decisions (decision_id, suggestion_id, decision, "
            "review_event_id, edited, reason, examiner, created_utc) "
            "VALUES (?, ?, 'rejected', NULL, 0, ?, ?, ?)",
            (decision_id, suggestion_id, reason, examiner, now))
        audit.append_event(case.conn, actor=examiner, action="ai_suggestion_rejected",
                           object_id=suggestion_id,
                           details={"message_id": row["message_id"], "decision_id": decision_id})
    return {"suggestion_id": suggestion_id, "message_id": row["message_id"],
            "decision_id": decision_id}
