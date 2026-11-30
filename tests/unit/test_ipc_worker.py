"""Az IPC worker egységtesztjei (M7, docs/adr/0001-ipc.md).

Ellenőrzött követelmények (plan.md 9. szakasz M7 tesztlista, worker oldal):
    - IPC verzióhiba: eltérő ``schema_version`` → strukturált hiba és leállás
      (3-as kód), a további kérések már nem futnak;
    - hibás JSON / boríték: hiba, de a munkamenet folytatódik;
    - review revízió: az IPC-n át is érvényes az optimistic concurrency;
    - lekérdezések (ügy, üzenetlista, részletek, képkockák, keresés, export);
    - háttérfeladat: azonnali ``accepted``, ``progress``, majd ``final``
      eredmény; megszakítás (``cancel``) → ``cancelled`` hiba;
    - a kimenet minden sora érvényes boríték (``schema_version`` = 1).

Előfeltételek:
    Videó nélküli, kész munkaváltozatú ügy (``review_seed``); a feldolgozási
    lánc a megszakítási tesztben helyettesítve (a valódi láncot a C#
    integrációs teszt futtatja).
"""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import Any

import pytest

from fct_engine.ipc import worker as worker_module
from fct_engine.ipc.protocol import SCHEMA_VERSION, parse_line
from fct_engine.ipc.worker import Worker
from fct_engine.jobs import CancelledByUser
from fct_engine.storage.case import CaseHandle
from review_seed import Seeded, SeedMessage, seed_case
from tests_support import EXAMINER


def msg(request_id: str, msg_type: str, payload: dict[str, Any], job_id: str | None = None,
        version: int = SCHEMA_VERSION) -> str:
    """Egy kimenő (GUI → worker) üzenet sora."""
    return json.dumps({"schema_version": version, "request_id": request_id, "job_id": job_id,
                       "type": msg_type, "payload": payload}, ensure_ascii=False)


def run_worker(case_dir: Path | None, lines: list[str]) -> tuple[int, list[dict[str, Any]]]:
    """A worker futtatása a megadott bemenettel; (kód, kimenő üzenetek)."""
    out = io.StringIO()
    worker = Worker(out, examiner=EXAMINER, case_dir=case_dir, heartbeat_interval=0)
    code = worker.run(io.StringIO("\n".join(lines) + "\n"))
    messages = [json.loads(line) for line in out.getvalue().splitlines()]
    for line in out.getvalue().splitlines():
        parse_line(line)  # minden kimenő sor érvényes boríték
    return code, messages


def by_request(messages: list[dict[str, Any]], request_id: str) -> list[dict[str, Any]]:
    """Egy kéréshez tartozó üzenetek."""
    return [m for m in messages if m["request_id"] == request_id]


@pytest.fixture
def seeded(case: CaseHandle) -> Seeded:
    """Kész munkaváltozat; a worker saját kapcsolatot nyit, ezért az ügyet lezárjuk."""
    seeded = seed_case(case, [SeedMessage("Szia, holnap talalkozunk?"), SeedMessage("OK"),
                              SeedMessage("Hozom a hűtőt", "outgoing")])
    return seeded


def test_schema_version_mismatch_stops_worker(case: CaseHandle) -> None:
    """Eltérő protokollverzió: strukturált hiba, 3-as kód, a további kérés nem fut."""
    code, messages = run_worker(None, [
        msg("r1", "start", {"command": "hello"}, version=2),
        msg("r2", "start", {"command": "hello"}),
    ])
    assert code == 3
    assert [m["payload"]["code"] for m in messages] == ["ipc_schema_mismatch"]
    assert messages[0]["request_id"] == "r1" and messages[0]["type"] == "error"


def test_invalid_messages_do_not_stop_session(case: CaseHandle) -> None:
    """Hibás JSON, többlet kulcs, ismeretlen parancs: hiba, a munkamenet folytatódik."""
    bad_envelope = json.dumps({"schema_version": 1, "request_id": "r2", "job_id": None,
                               "type": "start", "payload": {}, "extra": 1})
    code, messages = run_worker(None, [
        "{nem json", bad_envelope,
        msg("r3", "start", {"command": "nincs ilyen"}),
        msg("r4", "start", {"command": "case_info"}),
        msg("r5", "start", {"command": "hello"}),
    ])
    assert code == 0
    codes = [m["payload"].get("code") for m in messages if m["type"] == "error"]
    assert codes == ["ipc_invalid_message", "ipc_invalid_message", "ipc_unknown_command",
                     "ipc_no_case"]
    hello = by_request(messages, "r5")[0]
    assert hello["type"] == "result" and hello["payload"]["schema_version"] == 1


def test_queries_and_review_revision(case: CaseHandle, seeded: Seeded) -> None:
    """Lekérdezések; review IPC-n át, elavult revízió elutasítva."""
    root = case.root
    case.close()
    mid = seeded.message_ids[0]
    code, messages = run_worker(root, [
        msg("info", "start", {"command": "case_info"}),
        msg("list", "start", {"command": "list_messages"}),
        msg("upd", "review_update", {"message_id": mid, "field": "text",
                                     "value": "Szia, holnap találkozunk?",
                                     "expected_revision": 1, "reason": "ékezet"}),
        msg("stale", "review_update", {"message_id": mid, "field": "text", "value": "x",
                                       "expected_revision": 1, "reason": "régi nézet"}),
        msg("detail", "start", {"command": "message_detail", "message_id": mid}),
        msg("frames", "start", {"command": "frames", "evidence_id": seeded.evidence_id}),
        msg("search", "start", {"command": "search", "query": "talalkozunk", "folded": True}),
        msg("hist", "review_history", {"message_id": mid}),
        msg("export", "start", {"command": "export", "format": "json",
                                "output": str(root / "exports" / "ipc.json")}),
        msg("bye", "start", {"command": "shutdown"}),
        msg("after", "start", {"command": "hello"}),
    ])
    assert code == 0
    info = by_request(messages, "info")[0]["payload"]
    assert info["evidence"][0]["status_counts"] == {"unreviewed": 3}
    assert len(by_request(messages, "list")[0]["payload"]["messages"]) == 3
    assert by_request(messages, "upd")[0]["payload"]["revisions"] == {mid: 2}
    stale = by_request(messages, "stale")[0]
    assert stale["type"] == "error" and stale["payload"]["code"] == "stale_revision"
    assert stale["payload"]["details"]["current_revision"] == 2
    detail = by_request(messages, "detail")[0]["payload"]
    assert detail["message"]["text_verified"] == "Szia, holnap találkozunk?"
    assert detail["message"]["current"] is True
    source = detail["sources"][0]
    assert Path(source["frame_path"]).is_file() and Path(source["crop_path"]).is_file()
    assert source["ocr_text"] == "Szia, holnap talalkozunk?"
    assert len(by_request(messages, "frames")[0]["payload"]["frames"]) == 2
    assert [h["message_id"] for h in by_request(messages, "search")[0]["payload"]["hits"]] == [mid]
    assert len(by_request(messages, "hist")[0]["payload"]["events"]) == 1
    assert Path(by_request(messages, "export")[0]["payload"]["manifest_path"]).is_file()
    assert by_request(messages, "after") == []  # shutdown után nincs kiszolgálás


def test_background_job_progress_and_cancel(case: CaseHandle, seeded: Seeded,
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """Háttérfeladat: accepted → progress → megszakítás → ``cancelled`` (final)."""
    root = case.root
    case.close()

    def fake_process(_case: object, _evidence: str, **kwargs: Any) -> None:
        """Lassú lánc, amely a megszakításig fut."""
        kwargs["progress"]("frames", 0, 0)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if kwargs["cancel_check"]():
                raise CancelledByUser()
            time.sleep(0.01)
        raise AssertionError("a megszakítás nem érkezett meg")

    monkeypatch.setattr(worker_module, "run_process", fake_process)

    class SlowInput(io.StringIO):
        """A második sort csak az első feldolgozása után adja (valós idejű GUI)."""

        def __iter__(self):  # type: ignore[no-untyped-def]
            """Soronként, a cancel előtt rövid várakozással."""
            yield msg("p1", "start", {"command": "process",
                                      "evidence_id": seeded.evidence_id}) + "\n"
            yield msg("busy", "start", {"command": "process",
                                        "evidence_id": seeded.evidence_id}) + "\n"
            time.sleep(0.2)
            yield msg("c1", "cancel", {"target_request_id": "p1"}) + "\n"

    out = io.StringIO()
    code = Worker(out, examiner=EXAMINER, case_dir=root, heartbeat_interval=0).run(SlowInput())
    messages = [json.loads(line) for line in out.getvalue().splitlines()]
    assert code == 0
    job = by_request(messages, "p1")
    assert job[0]["type"] == "result" and job[0]["payload"]["accepted"] is True
    job_id = job[0]["job_id"]
    assert any(m["type"] == "progress" and m["job_id"] == job_id for m in job)
    final = job[-1]
    assert final["type"] == "error" and final["payload"]["code"] == "cancelled"
    assert final["payload"]["final"] is True and final["job_id"] == job_id
    assert by_request(messages, "busy")[0]["payload"]["code"] == "ipc_busy"
    assert by_request(messages, "c1")[0]["payload"] == {"cancelled": True, "job_id": job_id}


def test_heartbeat_is_sent(case: CaseHandle) -> None:
    """A worker életjelet küld (a GUI összeomlás-felismeréséhez)."""

    class Waiting(io.StringIO):
        """Rövid ideig nyitva tartott bemenet."""

        def __iter__(self):  # type: ignore[no-untyped-def]
            """Vár, majd lezárul."""
            time.sleep(0.35)
            return iter(())

    out = io.StringIO()
    Worker(out, examiner=EXAMINER, heartbeat_interval=0.1).run(Waiting())
    beats = [json.loads(x) for x in out.getvalue().splitlines()]
    assert len(beats) >= 2 and all(b["type"] == "heartbeat" for b in beats)
    assert beats[0]["payload"]["state"] == "idle"
