"""Feldolgozott, szintetikus ügy előállítása a desktop (C#) tesztekhez.

Cél:
    Az FCT.Tests valódi workeres és UI Automation smoke tesztjeinek
    előfeltétele: egy ügy, benne egy magyar, Signal-szerű szintetikus
    felvétel, a teljes lánccal feldolgozva (képkocka → layout → OCR →
    rekonstrukció). Mock nélkül, a CLI-vel azonos szolgáltatásokkal.

Használat:
    python tests/desktop_fixture.py <ügymappa> [--video-only <fájl>]

    Az ügymappa nem létezhet (az ügy újonnan jön létre). Kimenet: egy JSON
    sor a stdout-on (``case_dir``, ``evidence_id``, ``messages``).
    ``--video-only``: csak a tesztvideót készíti el (megszakítási teszthez).

Előfeltételek:
    ffmpeg, Tesseract (hun+eng), Windows rendszerbetűk. Hiányukban 3-as
    kóddal kilép (a C# teszt ezt kihagyásként jelzi).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "src" / "engine")]

from fct_engine.evidence.ingest import ingest_file  # noqa: E402
from fct_engine.evidence.probe import default_prober  # noqa: E402
from fct_engine.process import run_process  # noqa: E402
from fct_engine.storage.case import init_case  # noqa: E402
from synthetic_signal import render_signal_screen, sample_conversation  # noqa: E402
from synthetic_text import FONT_DIR, fonts_available  # noqa: E402
from tests_support import ramp, render_frames_to_video  # noqa: E402

#: A fixture vizsgálóazonosítója.
EXAMINER = "desktop-teszt"


def render_video(target: Path, frames_count: int = 40) -> Path:
    """Rövid, görgetett, magyar Signal-szerű felvétel."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or not fonts_available():
        print("ffmpeg vagy betűkészlet hiányzik", file=sys.stderr)
        raise SystemExit(3)
    messages = sample_conversation(11, count=8, group=False, hungarian=True, features=False)
    font = str(FONT_DIR / "segoeui.ttf")
    offsets = [0] * 6 + ramp(0, 600, max(frames_count - 12, 2)) + [600] * 6
    frames = [render_signal_screen(messages, width=1080, height=2400, scroll=o,
                                   font_file=font)[0] for o in offsets]
    return render_frames_to_video(ffmpeg, frames, target)


def main(argv: list[str]) -> int:
    """Belépési pont (lásd a modul leírását)."""
    if len(argv) >= 3 and argv[1] == "--video-only":
        print(json.dumps({"video": str(render_video(Path(argv[2]), frames_count=150))}))
        return 0
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    case_dir = Path(argv[1])
    work = case_dir.parent / f"{case_dir.name}-forras"
    work.mkdir(parents=True, exist_ok=True)
    video = render_video(work / "demo ő.mp4")
    with init_case(case_dir, examiner=EXAMINER, name="Desktop teszt") as case:
        evidence = ingest_file(case, video, examiner=EXAMINER, prober=default_prober())
        outcome = run_process(case, evidence.evidence_id, profile_name="signal-android",
                              examiner=EXAMINER)
        print(json.dumps({"case_dir": str(case_dir), "evidence_id": evidence.evidence_id,
                          "messages": outcome.reconstruct.messages, "ok": outcome.ok}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
