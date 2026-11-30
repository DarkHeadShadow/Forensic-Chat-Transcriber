"""M6 végponttól végpontig: CLI-ből feldolgozás, review, keresés, export, manifest.

Ellenőrzött követelmények (plan.md 9. szakasz M6 elfogadás és 15. szakasz):
    - szintetikus videó teljes feldolgozása a CLI-n át (case init → ingest →
      process), mock nélkül;
    - kézi javítás, jóváhagyás és keresés a CLI-ből (a műveletek a CLI-ben
      tesztelhetők);
    - export JSON/HTML/CSV/TXT formátumban és a manifest ellenőrzése
      (``verify-export``), az ügy naplójával egyeztetve;
    - új OCR-futás (más nyelvi beállítás) után a kézi javítás megmarad;
    - az audit lánc ép (``verify``).

Előfeltételek:
    ffmpeg, Tesseract (hun+eng), Windows rendszerbetűk; hiányukban skip.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from fct_engine.cli.main import run
from fct_engine.errors import InputError, ProcessingError
from fct_engine.ocr.tesseract import create_tesseract_engine
from synthetic_signal import render_signal_screen, sample_conversation
from synthetic_text import FONT_DIR, fonts_available
from tests_support import EXAMINER, ramp, render_frames_to_video

MARK = "ZÖLDŰRHAJÓ"


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Rövid, görgetett, magyar Signal-szerű felvétel."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or not fonts_available():
        pytest.skip("ffmpeg vagy a rendszerbetűk nem érhetők el")
    try:
        create_tesseract_engine().info("hun+eng")
    except (ProcessingError, InputError):
        pytest.skip("Tesseract hun+eng nem érhető el")
    messages = sample_conversation(7, count=8, group=False, hungarian=True, features=False)
    font = str(FONT_DIR / "segoeui.ttf")
    offsets = [0] * 6 + ramp(0, 700, 24) + [700] * 6
    frames = [render_signal_screen(messages, width=1080, height=2400, scroll=o,
                                   font_file=font)[0] for o in offsets]
    return render_frames_to_video(ffmpeg, frames, tmp_path_factory.mktemp("m6 ő") / "demo.mp4")


def cli(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, dict]:  # type: ignore[type-arg]
    """A CLI futtatása folyamaton belül; (kilépési kód, a JSON kimenet)."""
    capsys.readouterr()
    code = run([*args, "--json", "--examiner", EXAMINER])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


def test_end_to_end_review_search_export(tmp_path: Path, video: Path,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    """Teljes folyamat a CLI-n át, manifest-ellenőrzéssel és javítás-megőrzéssel."""
    case_dir = tmp_path / "Demo ügy"
    assert cli(capsys, "case", "init", "--case-dir", str(case_dir))[0] == 0
    code, ingest = cli(capsys, "ingest", "--case-dir", str(case_dir), "--input", str(video))
    assert code == 0
    evidence = str(ingest["evidence_id"])
    code, processed = cli(capsys, "process", "--case-dir", str(case_dir), "--evidence-id",
                          evidence, "--profile", "signal-android")
    assert code == 0 and processed["reconstruct"]["messages"] >= 6

    code, listing = cli(capsys, "review", "list", "--case-dir", str(case_dir))
    assert code == 0
    target = next(m for m in listing["messages"] if m["text"] and m["direction"] == "incoming")
    corrected = f"{target['text']} {MARK}"
    code, updated = cli(capsys, "review", "update", "--case-dir", str(case_dir), "--message-id",
                        target["message_id"], "--field", "text", "--value", corrected,
                        "--expected-revision", str(target["revision"]), "--reason",
                        "kézi javítás a kivágás alapján")
    assert code == 0
    revision = updated["revisions"][target["message_id"]]
    # Elavult revízióval a második módosítás elutasítva (3-as kód).
    assert cli(capsys, "review", "update", "--case-dir", str(case_dir), "--message-id",
               target["message_id"], "--field", "text", "--value", "x",
               "--expected-revision", str(target["revision"]), "--reason", "r")[0] == 3
    assert cli(capsys, "review", "approve", "--case-dir", str(case_dir), "--message-id",
               target["message_id"], "--expected-revision", str(revision))[0] == 0

    code, found = cli(capsys, "search", "--case-dir", str(case_dir), "--query", "zoldurhajo",
                      "--folded")
    assert code == 0 and [h["message_id"] for h in found["hits"]] == [target["message_id"]]
    assert found["hits"][0]["review_status"] == "corrected"

    exports = case_dir / "exports"
    for fmt in ("json", "html", "csv", "txt"):
        args = ["export", "--case-dir", str(case_dir), "--format", fmt, "--output",
                str(exports / f"demo.{fmt}")]
        if fmt == "json":
            args.append("--with-history")
        code, result = cli(capsys, *args)
        assert code == 0, result
        code, report = cli(capsys, "verify-export", "--manifest", result["manifest_path"],
                           "--case-dir", str(case_dir))
        assert code == 0 and report["registered_match"] is True
    data = json.loads((exports / "demo.json").read_text(encoding="utf-8"))
    exported = next(m for m in data["messages"] if m["message_id"] == target["message_id"])
    assert exported["text"] == corrected and exported["verified"] is True
    assert exported["sources"] and exported["sources"][0]["crop_sha256"]
    assert MARK in (exports / "demo.html").read_text(encoding="utf-8")

    # Új OCR-futás más nyelvi beállítással → új rekonstrukció; a javítás megmarad.
    code, rerun = cli(capsys, "process", "--case-dir", str(case_dir), "--evidence-id",
                      evidence, "--profile", "signal-android", "--lang", "hun")
    assert code == 0
    carry = rerun["reconstruct"]["carry_over"]
    assert carry["previous_job_id"] and carry["carried"] >= 1
    code, listing = cli(capsys, "review", "list", "--case-dir", str(case_dir))
    kept = [m for m in listing["messages"] if m["text"] == corrected]
    assert len(kept) == 1 and kept[0]["review_status"] in ("corrected", "needs_review")
    code, result = cli(capsys, "export", "--case-dir", str(case_dir), "--format", "json",
                       "--output", str(exports / "after-rerun.json"))
    assert code == 0
    assert cli(capsys, "verify-export", "--manifest", result["manifest_path"])[0] == 0
    # Módosított export: a manifest-ellenőrzés hibát jelez (3-as kód).
    (exports / "demo.csv").write_text("hamisított", encoding="utf-8")
    assert cli(capsys, "verify-export", "--manifest",
               str(exports / "demo.csv.manifest.json"))[0] == 3
    code, verify = cli(capsys, "verify", "--case-dir", str(case_dir))
    assert code == 0 and verify["audit_chain"]["ok"]
