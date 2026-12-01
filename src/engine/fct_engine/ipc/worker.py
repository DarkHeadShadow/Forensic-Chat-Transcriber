"""IPC worker: a C# GUI kiszolgálása JSON Lines üzenetekkel (M7).

Cél:
    A GUI (``FCT.exe``) a workert subprocessként, shell nélkül indítja
    (``python -m fct_engine worker``), és stdin/stdout-on, soronként egy JSON
    üzenettel kommunikál vele (docs/adr/0001-ipc.md). A worker az ügy
    adatbázisának egyetlen írója; a GUI SQL-t nem ír (plan.md 3. és 15.).

Parancsok (``start`` típus, ``payload.command``):
    ``hello`` (verzió-kézfogás), ``case_create``, ``case_open``, ``case_info``,
    ``list_messages``, ``message_detail``, ``frames``, ``search``,
    ``export``, ``verify_export``, ``ingest`` és ``process`` (háttérfeladat,
    ``progress`` üzenetekkel, ``cancel``-lel megszakítható), ``shutdown``.
    M10 (opcionális AI, csak kifejezett kérésre): ``ai_status``, ``ai_list``,
    ``ai_accept``, ``ai_reject`` és ``ai_suggest`` (háttérfeladat). Az AI
    kimenete elkülönített javaslat; elfogadása review esemény (lásd
    :mod:`fct_engine.ai.suggestions`).
    A review műveletek saját típusúak (``review_update`` … ``review_history``),
    a payload kulcsai a :mod:`fct_engine.review.service` paraméterei.

Válaszok:
    ``result`` (siker) vagy ``error`` (``code``, ``message``, ``details``,
    ``exit_code``), a kérés ``request_id``-jával. Háttérfeladatnál előbb egy
    azonnali ``result`` (``accepted``) jön a ``job_id``-val, majd ``progress``
    üzenetek, végül a feladat ``result`` / ``error`` üzenete ugyanazzal a
    ``request_id``-val és ``job_id``-val (``final: true``).

Heartbeat:
    A worker ``heartbeat_interval`` másodpercenként ``heartbeat`` üzenetet küld
    (állapot, futó feladatok); a GUI ennek elmaradásából és a folyamat
    kilépéséből ismeri fel az összeomlást.

Diagnosztika:
    A stderr-re csak technikai adat kerül (üzenettípus, hibakód, kivétel
    típusa) – chat tartalom és ügyadat soha (plan.md 3. szakasz).
"""

from __future__ import annotations

import io
import json
import sqlite3
import sys
import threading
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from fct_engine import __version__
from fct_engine.cli.exit_codes import ExitCode
from fct_engine.errors import FctError, InputError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.export.service import run_export, verify_export
from fct_engine.ipc.protocol import Envelope, ProtocolError, make_line, parse_line
from fct_engine.jobs import CancelledByUser
from fct_engine.process import run_process
from fct_engine.review import service
from fct_engine.review.search import search_messages
from fct_engine.review.working_set import active_job, job_inputs, message_source_ids
from fct_engine.storage.case import CaseHandle, init_case, open_case

if TYPE_CHECKING:
    # Csak típusellenőrzéshez; futásidőben lusta import (ADR 0004).
    from fct_engine.ai.minicpm import MiniCpmOcrEngine

#: A heartbeat alapértelmezett gyakorisága (másodperc).
DEFAULT_HEARTBEAT_S = 5.0

#: A progress üzenetek legkisebb időköze (másodperc) – a GUI ne fulladjon el.
PROGRESS_MIN_INTERVAL_S = 0.25


class _Writer:
    """Szálbiztos kimenet: egy üzenet = egy sor, azonnali ürítéssel."""

    def __init__(self, out: TextIO) -> None:
        """Létrehozza az írót."""
        self._out = out
        self._lock = threading.Lock()

    def send(self, request_id: str | None, msg_type: str, payload: dict[str, Any],
             job_id: str | None = None) -> None:
        """Egy üzenet kiírása."""
        line = make_line(request_id, msg_type, payload, job_id)
        with self._lock:
            self._out.write(line)
            self._out.flush()


@dataclass
class _Job:
    """Egy futó háttérfeladat."""

    job_id: str
    request_id: str
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


def _error_payload(error: BaseException) -> dict[str, Any]:
    """Strukturált hiba a kivételből (a CLI kilépési kódjaival egyező)."""
    if isinstance(error, FctError):
        return {"code": error.code, "message": error.message, "details": error.details,
                "exit_code": int(error.exit_code)}
    if isinstance(error, CancelledByUser | KeyboardInterrupt):
        return {"code": "cancelled", "message": "A feladat megszakítva.", "details": {},
                "exit_code": int(ExitCode.CANCELLED)}
    if isinstance(error, sqlite3.Error):
        return {"code": "database_error", "message": "Adatbázis-hiba.",
                "details": {"error": str(error)}, "exit_code": int(ExitCode.PROCESSING_ERROR)}
    if isinstance(error, OSError):
        return {"code": "filesystem_error", "message": "Fájlrendszer-hiba.",
                "details": {"error": str(error)}, "exit_code": int(ExitCode.PROCESSING_ERROR)}
    return {"code": "internal_error", "message": "Belső hiba a workerben.",
            "details": {"type": type(error).__name__},
            "exit_code": int(ExitCode.PROCESSING_ERROR)}


def _require(payload: dict[str, Any], key: str) -> Any:
    """Kötelező payload-kulcs."""
    if key not in payload or payload[key] is None:
        raise InputError("ipc_missing_field", "Hiányzó mező a kérésben.", {"field": key})
    return payload[key]


class Worker:
    """Egy GUI-munkamenet kiszolgálója (egy ügy egyszerre nyitva)."""

    def __init__(self, out: TextIO, *, examiner: str, case_dir: Path | None = None,
                 heartbeat_interval: float = DEFAULT_HEARTBEAT_S) -> None:
        """Létrehozza a workert.

        Args:
            out: A kimeneti csatorna (stdout).
            examiner: A vizsgáló azonosítója (minden auditált művelet szereplője).
            case_dir: Induláskor megnyitandó ügy (opcionális).
            heartbeat_interval: A heartbeat gyakorisága (másodperc; 0 = nincs).
        """
        self._writer = _Writer(out)
        self._examiner = examiner
        self._case: CaseHandle | None = None
        self._jobs: dict[str, _Job] = {}
        self._jobs_lock = threading.Lock()
        self._stop = threading.Event()
        self._heartbeat_interval = heartbeat_interval
        self._initial_case = case_dir
        self._commands: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "hello": self._hello, "case_create": self._case_create,
            "case_open": self._case_open, "case_info": self._case_info,
            "list_messages": self._list_messages, "message_detail": self._message_detail,
            "frames": self._frames, "search": self._search, "export": self._export,
            "verify_export": self._verify_export,
            "ai_status": self._ai_status, "ai_list": self._ai_list,
            "ai_accept": self._ai_accept, "ai_reject": self._ai_reject,
        }

    # --- életciklus ------------------------------------------------------------

    def run(self, inp: TextIO) -> int:
        """Az üzenetciklus futtatása a bemenet végéig vagy ``shutdown``-ig.

        Returns:
            Kilépési kód: 0 rendes leállás; 3 protokollverzió-ütközés.
        """
        if self._initial_case is not None:
            self._case = open_case(self._initial_case, examiner=self._examiner)
        heartbeat = None
        if self._heartbeat_interval > 0:
            heartbeat = threading.Thread(target=self._heartbeat_loop, daemon=True)
            heartbeat.start()
        code = 0
        try:
            for raw in inp:
                line = raw.strip()
                if not line:
                    continue
                try:
                    envelope = parse_line(line)
                except ProtocolError as error:
                    self._writer.send(error.request_id, "error",
                                      {"code": error.code, "message": error.message,
                                       "details": {}, "exit_code": 3})
                    print(f"ipc: {error.code}", file=sys.stderr)
                    if error.fatal:
                        code = int(ExitCode.INPUT_OR_INTEGRITY_ERROR)
                        break
                    continue
                if not self._dispatch(envelope):
                    break
        finally:
            self._shutdown()
            if heartbeat is not None:
                self._stop.set()
        return code

    def _shutdown(self) -> None:
        """Futó feladatok megszakítása és bevárása, majd az ügy lezárása."""
        self._stop.set()
        with self._jobs_lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            job.cancel.set()
        for job in jobs:
            if job.thread is not None:
                job.thread.join(timeout=60)
        if self._case is not None:
            self._case.close()
            self._case = None

    def _heartbeat_loop(self) -> None:
        """Rendszeres életjel (a GUI összeomlás-felismeréséhez)."""
        while not self._stop.wait(self._heartbeat_interval):
            with self._jobs_lock:
                running = [j.job_id for j in self._jobs.values()]
            self._writer.send("", "heartbeat", {"state": "busy" if running else "idle",
                                                "jobs": running})

    # --- elosztás ---------------------------------------------------------------

    def _dispatch(self, env: Envelope) -> bool:
        """Egy kérés kiszolgálása; ``False`` esetén a ciklus leáll."""
        try:
            if env.type == "heartbeat":
                self._writer.send(env.request_id, "heartbeat", {"state": "alive"})
                return True
            if env.type == "cancel":
                self._writer.send(env.request_id, "result", self._cancel(env))
                return True
            if env.type.startswith("review_"):
                self._writer.send(env.request_id, "result", self._review(env))
                return True
            if env.type != "start":
                raise InputError("ipc_unexpected_type", "Ez az üzenettípus nem kérés.",
                                 {"type": env.type})
            command = str(_require(env.payload, "command"))
            if command == "shutdown":
                self._writer.send(env.request_id, "result", {"shutdown": True})
                return False
            if command in ("process", "ingest", "ai_suggest"):
                self._start_job(env, command)
                return True
            handler = self._commands.get(command)
            if handler is None:
                raise InputError("ipc_unknown_command", "Ismeretlen parancs.",
                                 {"command": command})
            self._writer.send(env.request_id, "result", handler(env.payload))
        except BaseException as error:  # noqa: BLE001 - a munkamenetnek túl kell élnie
            # Minden kérés hibája strukturált választ kap; a worker fut tovább
            # (kivéve a KeyboardInterrupt-ot, amelyet továbbadunk).
            payload = _error_payload(error)
            self._writer.send(env.request_id, "error", payload)
            print(f"ipc: {env.type} → {payload['code']} ({type(error).__name__})",
                  file=sys.stderr)
            if payload["code"] == "internal_error":
                traceback.print_exc(limit=3, file=sys.stderr)
            if isinstance(error, KeyboardInterrupt):
                raise
        return True

    def _need_case(self) -> CaseHandle:
        """A nyitott ügy (különben hiba)."""
        if self._case is None:
            raise InputError("ipc_no_case", "Nincs megnyitott ügy.")
        return self._case

    # --- parancsok --------------------------------------------------------------

    def _hello(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Verzió-kézfogás és a nyitott ügy."""
        case = self._case
        return {"engine_version": __version__, "schema_version": 1,
                "examiner": self._examiner,
                "case": {"case_id": case.case_id, "case_dir": str(case.root)} if case else None}

    def _case_create(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Új ügy létrehozása és megnyitása."""
        self._ensure_idle()
        if self._case is not None:
            self._case.close()
            self._case = None
        self._case = init_case(Path(str(_require(payload, "case_dir"))),
                               examiner=self._examiner, name=payload.get("name"))
        return {"case_id": self._case.case_id, "case_dir": str(self._case.root)}

    def _case_open(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Meglévő ügy megnyitása."""
        self._ensure_idle()
        if self._case is not None:
            self._case.close()
            self._case = None
        self._case = open_case(Path(str(_require(payload, "case_dir"))),
                               examiner=self._examiner)
        return {"case_id": self._case.case_id, "case_dir": str(self._case.root)}

    def _ensure_idle(self) -> None:
        """Ügyváltás csak futó feladat nélkül."""
        with self._jobs_lock:
            if self._jobs:
                raise InputError("ipc_busy", "Futó feladat közben nem váltható ügy.")

    def _case_info(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Az ügy bizonyítékai, szegmensei és státusz-számlálói."""
        case = self._need_case()
        evidence = []
        for row in case.conn.execute("SELECT * FROM evidence WHERE case_id = ? "
                                     "ORDER BY imported_utc", (case.case_id,)).fetchall():
            job = active_job(case.conn, row["evidence_id"])
            counts: dict[str, int] = {}
            segments: list[dict[str, Any]] = []
            if job is not None:
                for status, n in case.conn.execute(
                        "SELECT m.review_status, COUNT(*) FROM messages m JOIN conversations c "
                        "ON c.conversation_id = m.conversation_id WHERE c.job_id = ? "
                        "GROUP BY 1", (job,)):
                    counts[str(status)] = int(n)
                segments = [{"conversation_id": r[0], "segment_index": r[1]} for r in
                            case.conn.execute("SELECT conversation_id, segment_index FROM "
                                              "conversations WHERE job_id = ? ORDER BY "
                                              "segment_index", (job,))]
            evidence.append({
                "evidence_id": row["evidence_id"], "original_filename": row["original_filename"],
                "sha256": row["sha256"], "media_kind": row["media_kind"],
                "integrity_status": row["integrity_status"],
                "media_path": str(case.root / row["stored_relpath"]),
                "active_job_id": job, "status_counts": counts, "segments": segments})
        return {"case_id": case.case_id, "case_dir": str(case.root), "evidence": evidence}

    def _list_messages(self, payload: dict[str, Any]) -> dict[str, Any]:
        """A munkaváltozat üzenetei (a GUI szűr és számol)."""
        case = self._need_case()
        rows = service.list_messages(case, evidence_id=payload.get("evidence_id"),
                                     statuses=payload.get("statuses"))
        for row in rows:
            extra = case.conn.execute(
                "SELECT m.timestamp_normalized, m.is_partial, m.text_verified, "
                "(SELECT f.video_position_us FROM message_sources s JOIN observations o "
                " ON o.observation_id = s.observation_id JOIN frames f ON f.frame_id = o.frame_id "
                " WHERE s.message_id = m.message_id ORDER BY f.decode_index LIMIT 1) AS pos "
                "FROM messages m WHERE m.message_id = ?", (row["message_id"],)).fetchone()
            row["timestamp_normalized"] = extra["timestamp_normalized"]
            row["is_partial"] = bool(extra["is_partial"])
            row["corrected_text"] = extra["text_verified"] is not None
            row["video_position_us"] = extra["pos"]
        return {"messages": rows}

    def _message_detail(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Egy üzenet minden adata: mezők, nyers OCR, források (képek), előzmény."""
        case = self._need_case()
        message_id = str(_require(payload, "message_id"))
        row = case.conn.execute(
            "SELECT m.*, c.evidence_id, c.segment_index, c.job_id AS segment_job_id "
            "FROM messages m JOIN conversations c ON c.conversation_id = m.conversation_id "
            "WHERE m.message_id = ?", (message_id,)).fetchone()
        if row is None:
            raise InputError("message_not_found", "Nincs ilyen üzenet.",
                             {"message_id": message_id})
        inputs = job_inputs(case.conn, str(row["segment_job_id"]))
        sources = []
        for obs_id, role, relation in message_source_ids(case.conn, message_id):
            src = case.conn.execute(
                "SELECT o.*, f.decode_index, f.pts, f.video_position_us, f.width, f.height, "
                "f.png_relpath FROM observations o JOIN frames f ON f.frame_id = o.frame_id "
                "WHERE o.observation_id = ?", (obs_id,)).fetchone()
            ocr = case.conn.execute(
                "SELECT text, engine, engine_version, confidence FROM ocr_attempts WHERE "
                "observation_id = ? AND job_id = ? AND region_kind = 'body' AND selected = 1",
                (obs_id, inputs.get("ocr_job_id"))).fetchone()
            sources.append({
                "observation_id": obs_id, "role": role, "relation": relation,
                "frame_id": src["frame_id"], "decode_index": src["decode_index"],
                "pts": src["pts"], "video_position_us": src["video_position_us"],
                "frame_width": src["width"], "frame_height": src["height"],
                "frame_path": str(case.root / src["png_relpath"]) if src["png_relpath"] else None,
                "crop_path": str(case.root / src["crop_relpath"]) if src["crop_relpath"] else None,
                "bbox": [src["bbox_x"], src["bbox_y"], src["bbox_width"], src["bbox_height"]],
                "layout_profile": src["layout_profile"],
                "ocr_text": ocr["text"] if ocr else None,
                "ocr_engine": f"{ocr['engine']} {ocr['engine_version']}" if ocr else None})
        fields = {k: row[k] for k in (
            "message_id", "conversation_id", "order_index", "direction", "sender_label",
            "text_candidate", "text_verified", "review_status", "is_partial", "timestamp_raw",
            "timestamp_normalized", "timestamp_status", "attachment_note", "origin", "revision",
            "merged_into_message_id", "split_from_message_id", "carried_from_message_id",
            "evidence_id", "segment_index")}
        fields["is_partial"] = bool(fields["is_partial"])
        fields["flags"] = json.loads(row["reconstruction_flags_json"] or "[]")
        fields["current"] = row["segment_job_id"] == active_job(case.conn, row["evidence_id"])
        return {"message": fields, "sources": sources,
                "history": service.review_history(case, message_id)}

    def _frames(self, payload: dict[str, Any]) -> dict[str, Any]:
        """A munkaváltozat képkockái (előző/következő képkocka navigációhoz)."""
        case = self._need_case()
        evidence_id = str(_require(payload, "evidence_id"))
        job = active_job(case.conn, evidence_id)
        frames_job = job_inputs(case.conn, job).get("frames_job_id") if job else None
        rows = case.conn.execute(
            "SELECT frame_id, decode_index, pts, video_position_us, width, height, png_relpath "
            "FROM frames WHERE job_id = ? ORDER BY decode_index", (frames_job,)).fetchall()
        return {"frames": [{"frame_id": r["frame_id"], "decode_index": r["decode_index"],
                            "pts": r["pts"], "video_position_us": r["video_position_us"],
                            "width": r["width"], "height": r["height"],
                            "frame_path": str(case.root / r["png_relpath"])
                            if r["png_relpath"] else None} for r in rows]}

    def _search(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Teljes szöveges keresés."""
        case = self._need_case()
        hits = search_messages(case, str(_require(payload, "query")),
                               folded=bool(payload.get("folded")),
                               prefix=bool(payload.get("prefix")),
                               statuses=payload.get("statuses"),
                               include_excluded=bool(payload.get("include_excluded")),
                               evidence_id=payload.get("evidence_id"))
        return {"hits": hits}

    def _export(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Export (a CLI ``export`` parancsával azonos szabályokkal)."""
        case = self._need_case()
        output = payload.get("output")
        result = run_export(case, fmt=str(_require(payload, "format")), examiner=self._examiner,
                            variant=str(payload.get("variant") or "current"),
                            output=Path(output) if output else None,
                            evidence_ids=payload.get("evidence_ids"),
                            include_excluded=bool(payload.get("include_excluded")),
                            with_history=bool(payload.get("with_history")),
                            csv_bom=bool(payload.get("csv_bom")))
        return result.to_dict()

    def _verify_export(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Export ellenőrzése a manifest alapján (a nyitott ügy naplójával)."""
        return verify_export(Path(str(_require(payload, "manifest"))), self._case)

    # --- AI-javaslatok (M10) -----------------------------------------------------

    def _ai_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        """A helyi AI-futtató és a modell ellenőrzése (modell-letöltés nincs)."""
        from fct_engine.ai.minicpm import PROMPT_VERSION  # noqa: PLC0415 - lusta (ADR 0004)

        engine = _ai_engine(payload)
        info = engine.info()
        return {"engine": info.engine, "runtime": info.version, "model": engine.settings.model,
                "model_digest": info.models[engine.settings.model],
                "prompt_version": PROMPT_VERSION}

    def _ai_list(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Javaslatok (szűrhető üzenetre, bizonyítékra, döntési állapotra)."""
        from fct_engine.ai import suggestions  # noqa: PLC0415 - lusta (ADR 0004)

        return {"suggestions": suggestions.list_suggestions(
            self._need_case(), message_id=payload.get("message_id"),
            evidence_id=payload.get("evidence_id"), status=payload.get("status"))}

    def _ai_accept(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Javaslat átvétele (review „update” + döntés egy tranzakcióban)."""
        from fct_engine.ai import suggestions  # noqa: PLC0415 - lusta (ADR 0004)

        return suggestions.accept_suggestion(
            self._need_case(), str(_require(payload, "suggestion_id")),
            expected_revision=int(_require(payload, "expected_revision")),
            reason=payload.get("reason"), examiner=self._examiner, text=payload.get("text"))

    def _ai_reject(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Javaslat elutasítása."""
        from fct_engine.ai import suggestions  # noqa: PLC0415 - lusta (ADR 0004)

        return suggestions.reject_suggestion(
            self._need_case(), str(_require(payload, "suggestion_id")),
            reason=payload.get("reason"), examiner=self._examiner)

    # --- review -----------------------------------------------------------------

    def _review(self, env: Envelope) -> dict[str, Any]:
        """A review műveletek (paraméterek a review.service szerint)."""
        case = self._need_case()
        p = env.payload
        ex = self._examiner
        if env.type == "review_history":
            mid = str(_require(p, "message_id"))
            return {"message_id": mid, "events": service.review_history(case, mid)}
        if env.type == "review_update":
            result = service.review_update(
                case, str(_require(p, "message_id")), field_name=str(_require(p, "field")),
                value=p.get("value"), expected_revision=int(_require(p, "expected_revision")),
                reason=p.get("reason"), examiner=ex, unknown=bool(p.get("unknown")),
                source_observation_id=p.get("source_observation_id"))
        elif env.type == "review_approve":
            result = service.review_approve(
                case, str(_require(p, "message_id")),
                expected_revision=int(_require(p, "expected_revision")), examiner=ex,
                reason=p.get("reason"))
        elif env.type == "review_exclude":
            result = service.review_exclude(
                case, str(_require(p, "message_id")),
                expected_revision=int(_require(p, "expected_revision")),
                reason=p.get("reason"), examiner=ex)
        elif env.type == "review_revert":
            result = service.review_revert(
                case, str(_require(p, "message_id")),
                expected_revision=int(_require(p, "expected_revision")), reason=p.get("reason"),
                examiner=ex, event_id=p.get("event_id"), to_original=bool(p.get("to_original")))
        elif env.type == "review_merge":
            result = service.review_merge(
                case, list(_require(p, "message_ids")),
                expected_revisions=[int(x) for x in _require(p, "expected_revisions")],
                reason=p.get("reason"), examiner=ex, text=p.get("text"))
        elif env.type == "review_split":
            result = service.review_split(
                case, str(_require(p, "message_id")), parts=list(_require(p, "parts")),
                expected_revision=int(_require(p, "expected_revision")),
                reason=p.get("reason"), examiner=ex, part_sources=p.get("part_sources"))
        elif env.type == "review_reorder":
            result = service.review_reorder(
                case, str(_require(p, "message_id")),
                expected_revision=int(_require(p, "expected_revision")),
                after_message_id=p.get("after_message_id"), reason=p.get("reason"),
                examiner=ex)
        else:  # review_add
            bbox = p.get("bbox")
            result = service.review_add(
                case, str(_require(p, "conversation_id")), text=str(_require(p, "text")),
                reason=p.get("reason"), examiner=ex, after_message_id=p.get("after_message_id"),
                observation_id=p.get("observation_id"), frame_id=p.get("frame_id"),
                bbox=tuple(int(v) for v in bbox) if bbox else None,  # type: ignore[arg-type]
                direction=str(p.get("direction") or "unknown"),
                sender_label=p.get("sender_label"), timestamp_raw=p.get("timestamp_raw"))
        return result.to_dict()

    # --- háttérfeladatok --------------------------------------------------------

    def _cancel(self, env: Envelope) -> dict[str, Any]:
        """Futó feladat megszakítása (``job_id`` vagy ``target_request_id`` alapján)."""
        target = env.job_id or env.payload.get("job_id")
        target_request = env.payload.get("target_request_id")
        with self._jobs_lock:
            for job in self._jobs.values():
                if job.job_id == target or job.request_id == target_request:
                    job.cancel.set()
                    return {"cancelled": True, "job_id": job.job_id}
        return {"cancelled": False}

    def _start_job(self, env: Envelope, command: str) -> None:
        """Háttérfeladat indítása; azonnali ``accepted`` válasz a ``job_id``-val."""
        case = self._need_case()
        with self._jobs_lock:
            if self._jobs:
                raise InputError("ipc_busy", "Már fut egy feladat; várja meg vagy szakítsa meg.")
            job = _Job(str(uuid.uuid4()), env.request_id)
            self._jobs[job.job_id] = job
        thread = threading.Thread(target=self._run_job, args=(job, command, env.payload,
                                                              case.root), daemon=True)
        job.thread = thread
        self._writer.send(env.request_id, "result", {"accepted": True, "command": command},
                          job.job_id)
        thread.start()

    def _run_job(self, job: _Job, command: str, payload: dict[str, Any], root: Path) -> None:
        """A háttérfeladat törzse (saját adatbázis-kapcsolattal)."""
        last = [0.0]

        def progress(stage: str, first: int, second: int) -> None:
            """Ritkított haladásjelzés."""
            now = time.monotonic()
            if now - last[0] >= PROGRESS_MIN_INTERVAL_S or first == 0:
                last[0] = now
                self._writer.send(job.request_id, "progress",
                                  {"stage": stage, "done": first, "secondary": second},
                                  job.job_id)

        try:
            with open_case(root, examiner=self._examiner) as case:
                if command == "ai_suggest":
                    from fct_engine.ai import suggestions  # noqa: PLC0415 - lusta (ADR 0004)

                    run = suggestions.generate_suggestions(
                        case, _ai_engine(payload), examiner=self._examiner,
                        evidence_id=payload.get("evidence_id"),
                        message_ids=payload.get("message_ids"),
                        progress=lambda done, total: progress("ai_suggest", done, total),
                        cancelled=job.cancel.is_set)
                    result: dict[str, Any] = {**run.to_dict(),
                                              "cancelled": job.cancel.is_set()}
                elif command == "ingest":
                    result = ingest_file(
                        case, Path(str(_require(payload, "path"))), examiner=self._examiner,
                        prober=default_prober(), with_sha512=bool(payload.get("sha512"))
                    ).to_dict()
                else:
                    outcome = run_process(
                        case, str(_require(payload, "evidence_id")),
                        profile_name=str(payload.get("profile") or "signal-android"),
                        examiner=self._examiner, lang=payload.get("lang"),
                        ocr_engine=payload.get("ocr_engine"), resume=bool(payload.get("resume")),
                        progress=progress, cancel_check=job.cancel.is_set)
                    result = {**outcome.to_dict(), "ok": outcome.ok}
            self._writer.send(job.request_id, "result", {**result, "final": True}, job.job_id)
        except BaseException as error:  # noqa: BLE001 - a hibát a GUI-nak jelentjük
            payload_out = _error_payload(error)
            self._writer.send(job.request_id, "error", {**payload_out, "final": True},
                              job.job_id)
            print(f"ipc job {command} → {payload_out['code']} ({type(error).__name__})",
                  file=sys.stderr)
        finally:
            with self._jobs_lock:
                self._jobs.pop(job.job_id, None)


def _ai_engine(payload: dict[str, Any]) -> MiniCpmOcrEngine:
    """Az AI-adapter a kérés (opcionális) beállításaiból; alapból a helyi Ollama."""
    from fct_engine.ai.minicpm import AiSettings, MiniCpmOcrEngine  # noqa: PLC0415

    defaults = AiSettings()
    return MiniCpmOcrEngine(AiSettings(
        endpoint=str(payload.get("endpoint") or defaults.endpoint),
        model=str(payload.get("model") or defaults.model),
        timeout_s=float(payload.get("timeout_s") or defaults.timeout_s),
        max_tokens=int(payload.get("max_tokens") or defaults.max_tokens)))


def run_worker(case_dir: str | None, examiner: str, heartbeat: float) -> int:
    """A ``worker`` CLI parancs belépési pontja (stdin/stdout UTF-8 JSON Lines).

    Returns:
        A kilépési kód.
    """
    # A Windows konzol kódlapja helyett mindig UTF-8 (a GUI így olvassa).
    if isinstance(sys.stdin, io.TextIOWrapper):
        sys.stdin.reconfigure(encoding="utf-8")
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    worker = Worker(sys.stdout, examiner=examiner,
                    case_dir=Path(case_dir) if case_dir else None, heartbeat_interval=heartbeat)
    return worker.run(sys.stdin)
