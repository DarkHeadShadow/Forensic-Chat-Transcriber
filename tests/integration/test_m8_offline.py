"""M8 offline-kapu: a teljes lánc hálózat nélkül fut (plan.md 3., 8., 10. szakasz).

Ellenőrzött követelmények:
    - a motor forráskódja nem importál hálózati modult (socket, ssl, urllib,
      http, requests, …) – futásidőben nincs külső adatforgalom. Egyetlen,
      dokumentált kivétel (ADR 0004, M10): az opcionális AI helyi futtatójának
      kliense (``ai/local_endpoint.py``), amely csak loopback címre csatlakozik,
      és csak AI-parancsnál töltődik be (a hagyományos lánc folyamatában a
      hálózati modul be sem töltődik – külön teszt);
    - a teljes munkafolyamat (ingest → feldolgozás → review → keresés →
      export → manifest-ellenőrzés → verify) lefut úgy, hogy a Python
      folyamatban minden hálózati kapcsolat (socket létrehozás, névfeloldás)
      kivételt dob;
    - a külső eszközök (ffmpeg, Tesseract) parancsai nem tartalmaznak hálózati
      protokollt (a bemenet csak fájl).

Előfeltételek:
    ffmpeg, Tesseract (hun+eng), Windows rendszerbetűk; hiányukban skip.

Korlát:
    A külön folyamatként futó ffmpeg/Tesseract hálózati hozzáférését ez a
    teszt nem tiltja le operációsrendszer-szinten (ahhoz tűzfal vagy VM kell;
    az offline telepítési teszt VM-ben: docs/RELEASE.md). Mindkét eszköz
    kizárólag helyi fájlt kap.
"""

from __future__ import annotations

import ast
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.evidence.verify import verify_case
from fct_engine.export.service import run_export, verify_export
from fct_engine.ocr.tesseract import create_tesseract_engine
from fct_engine.process import run_process
from fct_engine.review import service
from fct_engine.review.search import search_messages
from fct_engine.storage.case import CaseHandle
from synthetic_signal import render_signal_screen, sample_conversation
from synthetic_text import FONT_DIR, fonts_available
from tests_support import EXAMINER, ramp, render_frames_to_video

ENGINE = Path(__file__).resolve().parents[2] / "src" / "engine" / "fct_engine"

#: Tiltott (hálózati) modulok a motorban.
NETWORK_MODULES = {"socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "ftplib",
                   "smtplib", "poplib", "imaplib", "telnetlib", "xmlrpc", "websocket", "asyncio"}


class NetworkBlocked(AssertionError):
    """Hálózati hozzáférési kísérlet a tiltott szakaszban."""


#: Az egyetlen engedélyezett kivétel (ADR 0004): az opcionális AI loopback-kliense.
NETWORK_ALLOWED = {"ai/local_endpoint.py"}


def test_engine_imports_no_network_modules() -> None:
    """A motor modulja nem importál hálózati könyvtárat (kivéve az ADR 0004 szerinti AI-klienst)."""
    offenders = []
    for path in ENGINE.rglob("*.py"):
        if path.relative_to(ENGINE).as_posix() in NETWORK_ALLOWED:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            offenders += [f"{path.name}: {n}" for n in names if n.split(".")[0] in NETWORK_MODULES]
    assert offenders == []


def test_traditional_pipeline_loads_no_network_module() -> None:
    """A hagyományos lánc betöltésekor az AI HTTP-kliense nem töltődik be (ADR 0004).

    A CLI, az IPC worker, a feldolgozás, a review és az export modulja után a
    ``urllib.request`` és a ``http.client`` nem lehet a betöltött modulok
    között: ezeket csak az AI-parancs tölti be (lusta import).
    """
    code = "\n".join([
        "import sys",
        "import fct_engine.cli.main, fct_engine.ipc.worker, fct_engine.process",
        "import fct_engine.export.service, fct_engine.review.service",
        "print(','.join(m for m in ('urllib.request', 'http.client') if m in sys.modules))",
    ])
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True, env={**os.environ, "PYTHONPATH": str(ENGINE.parent)})
    assert done.stdout.strip() == ""

@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """Minden hálózati kísérlet kivételt dob; a kísérleteket és a külső parancsokat rögzíti."""
    log: dict[str, list[str]] = {"attempts": [], "commands": []}

    def blocked(*args: Any, **kwargs: Any) -> None:
        """Hálózati kísérlet: rögzítés és kivétel."""
        log["attempts"].append(repr(args)[:80])
        raise NetworkBlocked("hálózati hozzáférés a tiltott szakaszban")

    monkeypatch.setattr(socket, "socket", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    original = subprocess.Popen.__init__

    def recording_init(self: subprocess.Popen[Any], args: Any, *a: Any, **kw: Any) -> None:
        """A külső parancs rögzítése, majd az eredeti indítás."""
        log["commands"].append(" ".join(map(str, args)) if isinstance(args, list | tuple)
                               else str(args))
        original(self, args, *a, **kw)

    monkeypatch.setattr(subprocess.Popen, "__init__", recording_init)
    return log


def test_full_workflow_without_network(case: CaseHandle, tmp_path: Path,
                                       no_network: dict[str, list[str]]) -> None:
    """Ingest → feldolgozás → review → keresés → export → ellenőrzés, hálózat nélkül."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or not fonts_available():
        pytest.skip("ffmpeg vagy a rendszerbetűk nem érhetők el")
    try:
        create_tesseract_engine().info("hun+eng")
    except (ProcessingError, InputError):
        pytest.skip("Tesseract hun+eng nem érhető el")
    messages = sample_conversation(5, count=6, hungarian=True, features=False)
    font = str(FONT_DIR / "segoeui.ttf")
    frames = [render_signal_screen(messages, scroll=o, font_file=font)[0]
              for o in [0] * 4 + ramp(0, 300, 12) + [300] * 4]
    video = render_frames_to_video(ffmpeg, frames, tmp_path / "offline.mp4")

    evidence = ingest_file(case, video, examiner=EXAMINER, prober=default_prober())
    outcome = run_process(case, evidence.evidence_id, profile_name="signal-android",
                          examiner=EXAMINER)
    assert outcome.ok
    first = service.list_messages(case)[0]
    service.review_update(case, str(first["message_id"]), field_name="text",
                          value=f"{first['text']} offline", expected_revision=1,
                          reason="offline teszt", examiner=EXAMINER)
    assert search_messages(case, "offline")
    for fmt in ("json", "html", "csv", "txt"):
        result = run_export(case, fmt=fmt, examiner=EXAMINER,
                            output=case.root / "exports" / f"offline.{fmt}")
        assert verify_export(Path(result.manifest_path), case)["ok"]
    assert verify_case(case, examiner=EXAMINER).ok
    # Egyetlen hálózati kísérlet sem történt.
    assert no_network["attempts"] == []
    # A külső eszközök csak helyi fájlt kaptak (nincs hálózati protokoll a parancssorban).
    assert no_network["commands"], "külső eszköz futott (ffmpeg/Tesseract)"
    for command in no_network["commands"]:
        assert "://" not in command.replace("file:", ""), command
