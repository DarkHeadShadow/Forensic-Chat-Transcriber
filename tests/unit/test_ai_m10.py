"""M10 egységtesztek: helyi AI-végpont, gyanújelzések, MiniCPM-adapter, javaslatok.

Ellenőrzött követelmények (plan.md 13., 14. és M10):
    - futásidőben nincs külső adatforgalom: csak loopback végpont, proxy és
      átirányítás tiltva, méret- és időkorlát;
    - modellt nem tölt le: hiányzó modellnél hiba, nem letöltés;
    - az AI kimenete csak elkülönített javaslat (append-only), a nyers OCR és
      a munkaváltozat nem változik; elfogadás csak vizsgálói döntéssel, review
      eseménnyel, egy tranzakcióban;
    - a hallucináció jellegzetes mintái (ismétlés, prompt-visszhang, üres
      OCR melletti szöveg) jelzést kapnak.

A modellszervert egy valódi, helyi HTTP-szerver helyettesíti (``FakeOllama``):
az adapter HTTP-rétege így ténylegesen fut. A valódi modellel végzett
integrációs teszt: ``tests/integration/test_m10_minicpm.py``.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import cv2
import numpy as np
import pytest

from fct_engine.ai import local_endpoint
from fct_engine.ai.guards import assess, echoes_prompt, has_repetition
from fct_engine.ai.local_endpoint import LocalJsonClient, normalize_endpoint
from fct_engine.ai.minicpm import PROMPT, AiSettings, MiniCpmOcrEngine
from fct_engine.ai.suggestions import (
    accept_suggestion,
    generate_suggestions,
    list_suggestions,
    reject_suggestion,
)
from fct_engine.cli.main import run
from fct_engine.errors import InputError, ProcessingError
from fct_engine.review import service
from fct_engine.storage.case import CaseHandle
from review_seed import Seeded, SeedMessage, seed_case
from tests_support import EXAMINER

MODEL = "test/minicpm:latest"
DIGEST = "ab" * 32

#: A válaszadó függvény: (kérés JSON) → (HTTP-státusz, válasz JSON).
Responder = Callable[[dict[str, object]], tuple[int, dict[str, object]]]


class FakeOllama:
    """Helyi tesztszerver az Ollama API három végpontjával (version, tags, chat)."""

    def __init__(self) -> None:
        """Indítás egy szabad loopback porton, háttérszálon."""
        self.requests: list[dict[str, object]] = []
        self.responder: Responder = lambda _req: (200, {
            "message": {"content": "Szia"}, "done_reason": "stop"})
        self.models = [{"name": MODEL, "digest": DIGEST}]
        self.delay = 0.0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            """A kérések kiszolgálása a ``fake`` állapota szerint."""

            def log_message(self, *args: object) -> None:
                """Csendes napló (a teszt kimenetét ne szennyezze)."""

            def _send(self, status: int, body: dict[str, object] | bytes,
                      headers: dict[str, str] | None = None) -> None:
                """Válasz küldése (JSON vagy nyers bájtok, opcionális fejlécekkel)."""
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                """GET: verzió, modellista, átirányítás- és mérettesztek."""
                if self.path == "/api/version":
                    self._send(200, {"version": "0.0-test"})
                elif self.path == "/api/tags":
                    self._send(200, {"models": fake.models})
                elif self.path == "/redirect":
                    self._send(302, b"", {"Location": "http://127.0.0.1:9/api/version"})
                elif self.path == "/big":
                    self._send(200, b"{" + b" " * 4096 + b"}")
                else:
                    self._send(404, {"error": "nincs"})

            def do_POST(self) -> None:  # noqa: N802
                """POST /api/chat: a kérés rögzítése, a válasz a ``responder``-ből."""
                length = int(self.headers.get("Content-Length", "0"))
                request = json.loads(self.rfile.read(length))
                fake.requests.append(request)
                if fake.delay:
                    time.sleep(fake.delay)
                status, body = fake.responder(request)
                self._send(status, body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.endpoint = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        """Leállítás."""
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def fake() -> Iterator[FakeOllama]:
    """Futó tesztszerver."""
    server = FakeOllama()
    try:
        yield server
    finally:
        server.close()


def engine_for(fake: FakeOllama, **kwargs: object) -> MiniCpmOcrEngine:
    """Adapter a tesztszerverhez."""
    return MiniCpmOcrEngine(AiSettings(endpoint=fake.endpoint, model=MODEL,
                                       **kwargs))  # type: ignore[arg-type]


# =============================================================================
# Helyi végpont
# =============================================================================


@pytest.mark.parametrize(("url", "expected"), [
    ("http://127.0.0.1:11434", "http://127.0.0.1:11434"),
    ("http://localhost:11434/", "http://127.0.0.1:11434"),
    ("http://[::1]:8080", "http://[::1]:8080"),
    ("http://127.8.9.10:5", "http://127.8.9.10:5"),
])
def test_loopback_endpoints_accepted(url: str, expected: str) -> None:
    """A loopback címek elfogadottak; a ``localhost`` fix IP-re cserélődik (nincs DNS)."""
    assert normalize_endpoint(url) == expected


@pytest.mark.parametrize(("url", "code"), [
    ("http://10.0.0.5:11434", "ai_endpoint_not_local"),
    ("http://192.168.1.2:11434", "ai_endpoint_not_local"),
    ("http://example.com:11434", "ai_endpoint_not_local"),
    ("http://ollama.local:11434", "ai_endpoint_not_local"),
    ("https://127.0.0.1:11434", "ai_endpoint_invalid"),
    ("file:///c:/x", "ai_endpoint_invalid"),
    ("http://127.0.0.1", "ai_endpoint_invalid"),
    ("http://user:pw@127.0.0.1:1", "ai_endpoint_invalid"),
    ("http://127.0.0.1:1/api", "ai_endpoint_invalid"),
    ("http://127.0.0.1:1?x=1", "ai_endpoint_invalid"),
])
def test_non_local_endpoints_rejected(url: str, code: str) -> None:
    """Nem helyi, nem http, vagy útvonalat/hitelesítőt tartalmazó cím: hiba."""
    with pytest.raises(InputError) as info:
        normalize_endpoint(url)
    assert info.value.code == code


def test_proxy_environment_ignored(fake: FakeOllama, monkeypatch: pytest.MonkeyPatch) -> None:
    """A környezeti proxy nem érvényesül: a kérés közvetlenül a helyi szerverhez megy."""
    monkeypatch.setenv("HTTP_PROXY", "http://10.255.255.1:9")
    monkeypatch.setenv("http_proxy", "http://10.255.255.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    client = LocalJsonClient.create(fake.endpoint, 5)
    assert client.request("GET", "/api/version") == {"version": "0.0-test"}


def test_redirect_not_followed(fake: FakeOllama) -> None:
    """Az átirányítást nem követjük (a forgalom nem terelhető át)."""
    client = LocalJsonClient.create(fake.endpoint, 5)
    with pytest.raises(ProcessingError) as info:
        client.request("GET", "/redirect")
    assert info.value.code in ("ai_unavailable", "ai_http_error")


def test_response_size_limited(fake: FakeOllama, monkeypatch: pytest.MonkeyPatch) -> None:
    """A korlátnál nagyobb válasz hibát ad (nem olvassuk be korlátlanul)."""
    monkeypatch.setattr(local_endpoint, "MAX_RESPONSE_BYTES", 1024)
    with pytest.raises(ProcessingError) as info:
        LocalJsonClient.create(fake.endpoint, 5).request("GET", "/big")
    assert info.value.code == "ai_response_too_large"


def test_timeout_reported(fake: FakeOllama) -> None:
    """A lassú válasz ``ai_timeout`` hibát ad."""
    fake.delay = 1.5
    with pytest.raises(ProcessingError) as info:
        LocalJsonClient.create(fake.endpoint, 0.3).request("POST", "/api/chat", {})
    assert info.value.code == "ai_timeout"


def test_unreachable_server() -> None:
    """Nem futó szerver: ``ai_unavailable`` (nem kivétel-szivárgás).

    Windowson a zárt portra a kapcsolódás újrapróbál (≈ 2 s), ezért az
    időkorlát ennél bőven nagyobb, és rövid korlátnál ``ai_timeout`` is helyes.
    """
    with pytest.raises(ProcessingError) as info:
        LocalJsonClient.create("http://127.0.0.1:9", 10).request("GET", "/api/version")
    assert info.value.code in ("ai_unavailable", "ai_timeout")


# =============================================================================
# Gyanújelzések
# =============================================================================


def test_guards_detect_hallucination_patterns() -> None:
    """A próbamérésben látott minták: ismétlés, prompt-visszhang, kitalált szöveg."""
    looping = "Képen látható szöveget:\n" + "„Egyi élel,\n" * 40
    assert has_repetition(looping)
    assert has_repetition("abc " * 60)
    assert not has_repetition("Szia! Holnap délután ráérsz?\nMegbeszélnénk a részleteket.")
    assert echoes_prompt("Írd ki pontosan a képen látható szöveget", PROMPT)
    assert not echoes_prompt("Holnap meeting a lobbyban?", PROMPT)
    assert assess("Jásmas", truncated=False, prompt=PROMPT, baseline_text="") == [
        "text_where_ocr_empty"]
    assert assess("x" * 80, truncated=True, prompt=PROMPT, baseline_text="rövid") == [
        "much_longer_than_ocr", "truncated"]
    assert assess("Árvíztűrő tükörfúrógép", truncated=False, prompt=PROMPT,
                  baseline_text="Arvizturo tukorfurogep") == []


# =============================================================================
# Adapter
# =============================================================================


def test_engine_info_and_request_shape(fake: FakeOllama) -> None:
    """Verzió és lenyomat; a kérés determinisztikus, a kép a változatlan PNG."""
    engine = engine_for(fake)
    info = engine.info()
    assert info.engine == "minicpm-ocr" and info.version == "ollama 0.0-test"
    assert info.models == {MODEL: DIGEST}
    image = np.full((40, 120, 3), 255, dtype=np.uint8)
    cv2.putText(image, "Szia", (5, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
    output = engine.suggest(image)
    assert output.text == "Szia" and not output.truncated and len(output.input_sha256) == 64
    request = fake.requests[-1]
    assert request["model"] == MODEL and request["stream"] is False and request["think"] is False
    assert request["options"] == {"temperature": 0, "seed": 0, "num_predict": 384}
    message = request["messages"][0]  # type: ignore[index]
    assert message["content"] == PROMPT
    png = base64.b64decode(message["images"][0])
    decoded = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    assert np.array_equal(decoded, image)


def test_truncation_flag(fake: FakeOllama) -> None:
    """A tokenkorlátnál megszakadt kimenet ``truncated``."""
    fake.responder = lambda _r: (200, {"message": {"content": "a a a"}, "done_reason": "length"})
    assert engine_for(fake).suggest(np.zeros((10, 10, 3), np.uint8)).truncated


def test_missing_model_is_not_downloaded(fake: FakeOllama) -> None:
    """Hiányzó modell: hiba, és a szerver felé nem megy letöltési (pull) kérés."""
    fake.models = [{"name": "other:latest", "digest": DIGEST}]
    with pytest.raises(InputError) as info:
        engine_for(fake).info()
    assert info.value.code == "ai_model_not_found"
    assert fake.requests == []


# =============================================================================
# Javaslatok egy ügyben
# =============================================================================


TEXTS = ["Szia, holnap talalkozunk?", "OK", "Hozom a hűtőt", "Köszönöm szépen"]
AI_TEXT = {0: "Szia, holnap találkozunk?", 1: "OK", 2: "Hozom a hűtőt",
           3: "Köszönöm szépen\n" + "Köszönöm szépen\n" * 5}


@pytest.fixture
def seeded(case: CaseHandle) -> Seeded:
    """Négy üzenetes munkaváltozat (az elsőben ékezethiba)."""
    return seed_case(case, [SeedMessage(t, "incoming", f"9:0{i}") for i, t in enumerate(TEXTS)])


def scripted(fake: FakeOllama, seeded: Seeded, case: CaseHandle) -> None:
    """A szerver az üzenet sorrendjében előre megadott szöveget ad vissza."""
    counter = {"n": 0}

    def respond(_request: dict[str, object]) -> tuple[int, dict[str, object]]:
        """A soron következő előre megadott válasz."""
        index = counter["n"]
        counter["n"] += 1
        return 200, {"message": {"content": AI_TEXT[index]}, "done_reason": "stop"}

    fake.responder = respond


def snapshot(case: CaseHandle) -> list[dict[str, object]]:
    """A munkaváltozat teljes állapota (összevetéshez)."""
    return [dict(r) for r in case.conn.execute("SELECT * FROM messages ORDER BY message_id")]


def test_generate_keeps_messages_untouched(fake: FakeOllama, case: CaseHandle,
                                           seeded: Seeded) -> None:
    """A javaslatkészítés semmit nem ír a messages táblába; minden adat rögzül."""
    scripted(fake, seeded, case)
    before = snapshot(case)
    run_info = generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    assert snapshot(case) == before
    assert (run_info.created, run_info.different, run_info.flagged, run_info.errors) == (4, 2, 1, 0)
    rows = {r["message_id"]: r for r in list_suggestions(case)}
    first = rows[seeded.message_ids[0]]
    assert first["text"] == "Szia, holnap találkozunk?" and first["decision"] == "pending"
    assert first["comparison"] == "different" and first["flags"] == []
    assert first["model_digest"] == DIGEST and first["observation_id"] == seeded.observation_ids[0]
    assert rows[seeded.message_ids[1]]["comparison"] == "same"
    assert "repetition" in rows[seeded.message_ids[3]]["flags"]  # type: ignore[operator]
    # Az audit naplóba nem kerül chat tartalom.
    details = " ".join(r[0] for r in case.conn.execute(
        "SELECT details_json FROM audit_events WHERE action LIKE 'ai_%'"))
    assert DIGEST in details and "találkozunk" not in details and "Hozom" not in details


def test_suggestions_append_only(fake: FakeOllama, case: CaseHandle, seeded: Seeded) -> None:
    """A javaslat és a döntés táblája nem módosítható és nem törölhető."""
    scripted(fake, seeded, case)
    generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    with pytest.raises(sqlite3.DatabaseError):
        case.conn.execute("UPDATE ai_suggestions SET text = 'x'")
    with pytest.raises(sqlite3.DatabaseError):
        case.conn.execute("DELETE FROM ai_suggestions")


def test_accept_is_review_update(fake: FakeOllama, case: CaseHandle, seeded: Seeded) -> None:
    """Elfogadás: review „update” (needs_review), AI-eredet az indoklásban, döntéssor."""
    scripted(fake, seeded, case)
    generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    target = seeded.message_ids[0]
    suggestion = list_suggestions(case, message_id=target)[0]
    with pytest.raises(InputError) as info:
        accept_suggestion(case, str(suggestion["suggestion_id"]), expected_revision=1,
                          reason=" ", examiner=EXAMINER)
    assert info.value.code == "reason_required"
    result = accept_suggestion(case, str(suggestion["suggestion_id"]), expected_revision=1,
                               reason="A kivágáson ékezetes", examiner=EXAMINER)
    row = case.conn.execute("SELECT * FROM messages WHERE message_id = ?", (target,)).fetchone()
    assert row["text_verified"] == "Szia, holnap találkozunk?"
    assert row["text_candidate"] == TEXTS[0] and row["review_status"] == "needs_review"
    history = service.review_history(case, target)
    assert history[-1]["event_id" if "event_id" in history[-1] else "review_event_id"] \
        == result["review_event_id"]
    assert "AI-javaslat" in str(history[-1]["reason"])
    assert list_suggestions(case, message_id=target)[0]["decision"] == "accepted"
    with pytest.raises(InputError) as info:
        reject_suggestion(case, str(suggestion["suggestion_id"]), reason="x", examiner=EXAMINER)
    assert info.value.code == "ai_suggestion_decided"


def test_accept_stale_revision_is_atomic(fake: FakeOllama, case: CaseHandle,
                                         seeded: Seeded) -> None:
    """Elavult revíziónál sem javítás, sem döntés nem jön létre."""
    scripted(fake, seeded, case)
    generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    suggestion = list_suggestions(case, message_id=seeded.message_ids[0])[0]
    with pytest.raises(InputError) as info:
        accept_suggestion(case, str(suggestion["suggestion_id"]), expected_revision=7,
                          reason="ok", examiner=EXAMINER)
    assert info.value.code == "stale_revision"
    assert case.conn.execute("SELECT COUNT(*) FROM ai_suggestion_decisions").fetchone()[0] == 0
    assert case.conn.execute("SELECT COUNT(*) FROM review_events").fetchone()[0] == 0


def test_accept_edited_and_reject(fake: FakeOllama, case: CaseHandle, seeded: Seeded) -> None:
    """Szerkesztett átvétel (``edited``) és elutasítás (az üzenet nem változik)."""
    scripted(fake, seeded, case)
    generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    edited = list_suggestions(case, message_id=seeded.message_ids[3])[0]
    result = accept_suggestion(case, str(edited["suggestion_id"]), expected_revision=1,
                               reason="Csak egyszer szerepel", examiner=EXAMINER,
                               text="Köszönöm szépen!")
    assert result["edited"] is True
    rejected = list_suggestions(case, message_id=seeded.message_ids[1])[0]
    before = snapshot(case)
    reject_suggestion(case, str(rejected["suggestion_id"]), reason="Azonos", examiner=EXAMINER)
    assert snapshot(case) == before
    assert [r["decision"] for r in list_suggestions(case, status="rejected")] == ["rejected"]


def test_per_crop_error_recorded_and_run_continues(fake: FakeOllama, case: CaseHandle,
                                                   seeded: Seeded) -> None:
    """Egy kivágás szerverhibája hibás javaslatsor; a futás a többivel folytatódik."""
    counter = {"n": 0}

    def respond(_request: dict[str, object]) -> tuple[int, dict[str, object]]:
        """A második kérésre szerverhiba, a többire szöveg."""
        counter["n"] += 1
        if counter["n"] == 2:
            return 500, {"error": "boom"}
        return 200, {"message": {"content": "x"}, "done_reason": "stop"}

    fake.responder = respond
    run_info = generate_suggestions(case, engine_for(fake), examiner=EXAMINER)
    assert run_info.created == 4 and run_info.errors == 1
    failed = list_suggestions(case, message_id=seeded.message_ids[1])[0]
    assert failed["status"] == "error" and failed["error_code"] == "ai_http_error"
    with pytest.raises(InputError) as info:
        accept_suggestion(case, str(failed["suggestion_id"]), expected_revision=1,
                          reason="x", examiner=EXAMINER)
    assert info.value.code == "ai_suggestion_unusable"


def test_unavailable_runtime_writes_nothing(case: CaseHandle, seeded: Seeded) -> None:
    """Elérhetetlen futtatónál a futás el sem indul, és az ügybe semmi nem íródik."""
    audit_before = case.conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
    engine = MiniCpmOcrEngine(AiSettings(endpoint="http://127.0.0.1:9", model=MODEL,
                                         timeout_s=2))
    with pytest.raises(ProcessingError):
        generate_suggestions(case, engine, examiner=EXAMINER)
    assert case.conn.execute("SELECT COUNT(*) FROM ai_suggestions").fetchone()[0] == 0
    assert case.conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0] == audit_before


# =============================================================================
# CLI
# =============================================================================


def test_cli_rejects_remote_endpoint(capsys: pytest.CaptureFixture[str]) -> None:
    """Nem helyi végpont: 3-as kilépési kód, hálózati kérés nélkül."""
    code = run(["ai", "status", "--endpoint", "http://10.0.0.5:11434", "--json"])
    assert code == 3
    assert "ai_endpoint_not_local" in capsys.readouterr().out


def test_cli_suggest_list_accept(fake: FakeOllama, case: CaseHandle, seeded: Seeded,
                                 capsys: pytest.CaptureFixture[str]) -> None:
    """A teljes CLI-folyamat: status → suggest → list → accept."""
    scripted(fake, seeded, case)
    case_dir = str(case.root)
    case.close()
    common = ["--json", "--examiner", EXAMINER]
    assert run(["ai", "status", "--endpoint", fake.endpoint, "--model", MODEL, *common]) == 0
    assert json.loads(capsys.readouterr().out)["model_digest"] == DIGEST
    assert run(["ai", "suggest", "--case-dir", case_dir, "--endpoint", fake.endpoint,
                "--model", MODEL, *common]) == 0
    assert json.loads(capsys.readouterr().out)["created"] == 4
    assert run(["ai", "list", "--case-dir", case_dir, "--message-id", seeded.message_ids[0],
                *common]) == 0
    suggestion = json.loads(capsys.readouterr().out)["suggestions"][0]
    assert run(["ai", "accept", "--case-dir", case_dir, "--suggestion-id",
                suggestion["suggestion_id"], "--expected-revision", "1", "--reason", "ékezet",
                *common]) == 0
    assert json.loads(capsys.readouterr().out)["revision"] == 2



# =============================================================================
# IPC (a GUI felé)
# =============================================================================


def test_ipc_ai_commands(fake: FakeOllama, case: CaseHandle, seeded: Seeded) -> None:
    """IPC: ai_status → ai_suggest (háttérfeladat) → ai_list → ai_accept / ai_reject."""
    import io  # noqa: PLC0415

    from fct_engine.ipc.protocol import SCHEMA_VERSION  # noqa: PLC0415
    from fct_engine.ipc.worker import Worker  # noqa: PLC0415

    scripted(fake, seeded, case)
    root = case.root
    case.close()
    out = io.StringIO()
    runtime = {"endpoint": fake.endpoint, "model": MODEL}

    def line(request_id: str, payload: dict[str, object]) -> str:
        """Egy ``start`` kérés sora."""
        return json.dumps({"schema_version": SCHEMA_VERSION, "request_id": request_id,
                           "job_id": None, "type": "start", "payload": payload}) + "\n"

    def replies(request_id: str) -> list[dict[str, Any]]:
        """Az eddig kiírt válaszok egy kérésre."""
        return [m for m in (json.loads(x) for x in out.getvalue().splitlines())
                if m["request_id"] == request_id]

    class Gui(io.StringIO):
        """A GUI viselkedése: a következő kérés a feladat végét bevárja."""

        def __iter__(self):  # type: ignore[no-untyped-def]
            """Kérések sorban; a javaslatlista a háttérfeladat vége után."""
            yield line("s", {"command": "ai_status", **runtime})
            yield line("g", {"command": "ai_suggest", **runtime})
            deadline = time.monotonic() + 20
            while not any(m["payload"].get("final") for m in replies("g")):
                if time.monotonic() > deadline:
                    raise AssertionError("az ai_suggest nem fejeződött be")
                time.sleep(0.05)
            yield line("l", {"command": "ai_list", "message_id": seeded.message_ids[0]})
            time.sleep(0.2)
            suggestion = replies("l")[0]["payload"]["suggestions"][0]["suggestion_id"]
            yield line("a", {"command": "ai_accept", "suggestion_id": suggestion,
                             "expected_revision": 1, "reason": "ékezet"})
            yield line("r", {"command": "ai_reject", "suggestion_id": suggestion,
                             "reason": "már döntött"})

    assert Worker(out, examiner=EXAMINER, case_dir=root, heartbeat_interval=0).run(Gui()) == 0
    assert replies("s")[0]["payload"]["model_digest"] == DIGEST
    final = replies("g")[-1]
    assert final["type"] == "result" and final["payload"]["created"] == 4
    assert replies("a")[0]["type"] == "result" and replies("a")[0]["payload"]["revision"] == 2
    assert replies("r")[0]["type"] == "error"
    assert replies("r")[0]["payload"]["code"] == "ai_suggestion_decided"
