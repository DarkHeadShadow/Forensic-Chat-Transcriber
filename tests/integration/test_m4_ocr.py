"""M4 integrációs tesztek: valódi Tesseract OCR (mock nélkül – plan.md 14. szakasz).

Ellenőrzött követelmények (plan.md 9. szakasz, M4 és 6.4):
    - Motorverzió és modell-lenyomat rögzül; HU ékezetes minták; offline futás
      (helyi motor és nyelvi adat, hálózati hozzáférés nélkül).
    - Hibás modell kezelése: hiányzó nyelv, sérült modellfájl, eltérő
      (rögzített) lenyomat – mind strukturált hiba.
    - Üres és csak-emoji buboréknál nem keletkezik kitalált szöveg; az emoji
      piktogramként jelölt.
    - Teljes ``process`` (képkocka → layout → OCR) magyar, TrueType-betűs
      Signal-szerű videón; a kiválasztott szöveg a ground truth-hoz mérve.

Előfeltételek:
    Tesseract és ``hun``/``eng`` nyelvi adat (``FCT_TESSDATA``), ffmpeg, a
    Windows rendszerbetűk; hiányukban a tesztek kihagyásra kerülnek.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.layout.evaluate import iou
from fct_engine.layout.pipeline import run_layout_job
from fct_engine.ocr.engine import OcrConfig
from fct_engine.ocr.metrics import TextScore, score_text
from fct_engine.ocr.pipeline import run_ocr_job
from fct_engine.ocr.preprocess import prepare
from fct_engine.ocr.tesseract import TesseractEngine, create_tesseract_engine
from fct_engine.profile import load_profile
from fct_engine.storage.case import CaseHandle
from fct_engine.video.pipeline import run_frame_job
from synthetic_signal import render_signal_screen, sample_conversation
from synthetic_text import FONT_DIR, build_dataset, fonts_available, render_bubble
from tests_support import EXAMINER, ramp, render_frames_to_video


@pytest.fixture(scope="module")
def engine() -> TesseractEngine:
    """A valódi Tesseract a projekt nyelvi adataival; hiányában skip."""
    try:
        tess = create_tesseract_engine()
        tess.info("hun+eng")
    except (ProcessingError, InputError) as exc:
        pytest.skip(f"Tesseract / hun+eng nem érhető el: {exc.code}")
    if not fonts_available():
        pytest.skip("Hiányzó Windows rendszerbetűk")
    return tess


def test_engine_identity_recorded(engine: TesseractEngine) -> None:
    """A motorverzió és a modell-lenyomatok elérhetők, és a profil rögzítéseivel egyeznek."""
    info = engine.info("hun+eng")
    assert info.engine == "tesseract" and info.version.startswith("5.")
    assert set(info.models) == {"hun", "eng"}
    assert info.models == load_profile("signal-android").ocr.model_sha256


def test_hungarian_accuracy_and_no_invention(engine: TesseractEngine) -> None:
    """Kicsinyített mintakészlet (alapértelmezett ``gray_norm`` változat).

    Elvárás: CER ≤ 2%, ékezetes betűk ≥ 99% helyesek, és üres / csak-emoji
    buborékra nincs kitalált szöveg. (Mért M4-ben: CER 0,68%, ékezet 402/402,
    kitalálás 0/12.)
    """
    total = TextScore()
    for sample in build_dataset(small=True):
        prepared = prepare(sample.image, "gray_norm")
        result = engine.recognize(prepared.image, "hun+eng", OcrConfig(6, 1))
        total.add(score_text(sample.reference, result.text))
    summary = total.to_dict()
    assert total.cer <= 0.02, summary
    assert total.accented_correct >= 0.99 * total.accented, summary
    assert total.empty_violations == 0, summary


def test_emoji_is_marked_not_transcribed(engine: TesseractEngine) -> None:
    """Az emoji piktogramként jelölt, a szövegben nem jelenik meg karakter helyette."""
    image = render_bubble("Köszi \U0001F44D", "segoeui.ttf", 30, "blue_out")
    prepared = prepare(image, "gray_norm")
    assert len(prepared.pictographs) == 1
    text = engine.recognize(prepared.image, "hun+eng", OcrConfig(7, 1)).text
    assert text.strip() == "Köszi"


def test_missing_language_is_structured_error(engine: TesseractEngine, tmp_path: Path) -> None:
    """Hiányzó nyelvi adat: ``ocr_language_missing`` (nem csendes visszaesés)."""
    broken = TesseractEngine(engine.executable, tmp_path)
    with pytest.raises(InputError) as info:
        broken.info("hun+eng")
    assert info.value.code == "ocr_language_missing"


def test_corrupted_model_is_structured_error(engine: TesseractEngine, tmp_path: Path) -> None:
    """Sérült (csonkolt) modellfájl: a felismerés ``ocr_engine_failed`` hibát ad."""
    assert engine.tessdata_dir is not None
    for lang in ("eng", "osd"):
        shutil.copy(engine.tessdata_dir / f"{lang}.traineddata", tmp_path)
    data = (engine.tessdata_dir / "hun.traineddata").read_bytes()
    (tmp_path / "hun.traineddata").write_bytes(data[: len(data) // 3])
    broken = TesseractEngine(engine.executable, tmp_path)
    image = render_bubble("Árvíztűrő", "segoeui.ttf", 30, "light_in")
    with pytest.raises(ProcessingError) as info:
        broken.recognize(image, "hun+eng", OcrConfig(7, 1))
    assert info.value.code == "ocr_engine_failed"


def test_pinned_hash_mismatch_is_refused(engine: TesseractEngine) -> None:
    """A profilban rögzítettől eltérő modell nem használható (``ocr_model_hash_mismatch``)."""
    assert engine.tessdata_dir is not None
    pinned = TesseractEngine(engine.executable, engine.tessdata_dir, {"hun": "0" * 64})
    with pytest.raises(ProcessingError) as info:
        pinned.info("hun+eng")
    assert info.value.code == "ocr_model_hash_mismatch"


#: Magyar, csoportos üzenetsor és görgetés az end-to-end teszthez.
MESSAGES = sample_conversation(31, count=16, group=True, hungarian=True)
OFFSETS = [0] * 10 + ramp(0, 900, 40) + [900] * 10
FONT = str(FONT_DIR / "segoeui.ttf")


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory, engine: TesseractEngine) -> Path:
    """Magyar, TrueType-betűs Signal-szerű felvétel (x264)."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None:
        pytest.skip("ffmpeg nem érhető el")
    frames = [render_signal_screen(MESSAGES, width=1080, height=2400, group=True, scroll=o,
                                   font_file=FONT)[0] for o in OFFSETS]
    return render_frames_to_video(ffmpeg, frames, tmp_path_factory.mktemp("m4 ő") / "hu.mp4")


def test_end_to_end_ocr(case: CaseHandle, video: Path, engine: TesseractEngine) -> None:
    """Teljes lánc: a kiválasztott OCR-szöveg a ground truth-hoz mérve, jelzésekkel."""
    profile = load_profile("signal-android")
    evidence_id = ingest_file(case, video, examiner=EXAMINER, prober=default_prober()).evidence_id
    frames = run_frame_job(case, evidence_id, examiner=EXAMINER, config=profile.selection,
                           profile=profile.name)
    layout = run_layout_job(case, evidence_id, frames.job_id, examiner=EXAMINER, profile=profile)
    engine_pinned = create_tesseract_engine(profile.ocr.model_sha256)
    ocr = run_ocr_job(case, evidence_id, layout.job_id, examiner=EXAMINER,
                      engine=engine_pinned, settings=profile.ocr)
    assert ocr.status == "SUCCEEDED" and ocr.errors == 0
    assert ocr.attempts == ocr.regions * len(profile.ocr.variants)

    body, footer, sender = TextScore(), TextScore(), TextScore()
    for frame in case.conn.execute("SELECT frame_id, decode_index FROM frames WHERE job_id = ?",
                                   (frames.job_id,)):
        _, truth = render_signal_screen(MESSAGES, width=1080, height=2400, group=True,
                                        scroll=OFFSETS[frame["decode_index"]], font_file=FONT)
        for obs in case.conn.execute(
                "SELECT * FROM observations WHERE frame_id = ? AND job_id = ?",
                (frame["frame_id"], layout.job_id)):
            box = (obs["bbox_x"], obs["bbox_y"], obs["bbox_width"], obs["bbox_height"])
            match = max(truth.bubbles, key=lambda t: iou(t.bbox, box))
            if obs["is_partial_top"] or obs["is_partial_bottom"]:
                continue  # csonkolt buborék: a ground truth szövege nem teljesen látható
            attempts = {r["region_kind"]: r for r in case.conn.execute(
                "SELECT * FROM ocr_attempts WHERE observation_id = ? AND job_id = ? "
                "AND selected = 1", (obs["observation_id"], ocr.job_id))}
            body.add(score_text(match.body_text, attempts["body"]["text"] or ""))
            if match.footer_text and "footer" in attempts:
                footer.add(score_text(match.footer_text,
                                      (attempts["footer"]["text"] or "").split()[0]))
            if match.sender_text and "sender" in attempts:
                sender.add(score_text(match.sender_text, attempts["sender"]["text"] or ""))
            # A szódobozok a képkocka koordinátáiban, a buborékon belül vannak.
            for word in json.loads(attempts["body"]["boxes_json"]):
                x, y, w, h = word["box"]
                assert box[0] <= x and box[1] <= y
                assert x + w <= box[0] + box[2] and y + h <= box[1] + box[3]
    # A mért értékek a jelentéshez (pytest -s mellett látszanak).
    print("E2E törzs:", body.to_dict(), "lábléc:", footer.to_dict(), "feladó:",
          sender.to_dict())
    assert body.samples >= 5
    assert body.cer <= 0.03, body.to_dict()
    assert body.accented_correct >= 0.97 * body.accented, body.to_dict()
    assert footer.cer <= 0.05, footer.to_dict()
    assert sender.samples >= 1 and sender.cer <= 0.05, sender.to_dict()

    # Ismételt futás: újrahasznosít, nem duplikál; a kísérletek append-only-k.
    again = run_ocr_job(case, evidence_id, layout.job_id, examiner=EXAMINER,
                        engine=engine_pinned, settings=profile.ocr)
    assert again.reused and again.attempts == ocr.attempts
    import sqlite3

    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        case.conn.execute("UPDATE ocr_attempts SET text = 'x'")
