"""M8: ékezetes (ANSI-n kívüli) útvonalak a külső OCR-eszközzel.

Ellenőrzött követelmény:
    A Windows-os Tesseract a parancssori argumentumokat ANSI-kódlapra alakítja,
    így a „ő”/„ű” betűs útvonal (pl. „Győr”, „Kővári” felhasználónév vagy
    mappanév) torzulna, és a nyelvi adat nem lenne található (az alpha csomag
    telepítési tesztjén talált hiba). A nyelvi adatmappát ezért
    munkakönyvtárként adjuk át; az OCR és a ``doctor`` is működik ilyen mappával.

Előfeltétel: Tesseract és a helyi hun/eng nyelvi adat; hiányukban skip.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest

from fct_engine.cli.doctor import parse_tesseract_languages, run_probe
from fct_engine.errors import InputError, ProcessingError
from fct_engine.ocr.engine import OcrConfig
from fct_engine.ocr.tesseract import create_tesseract_engine
from synthetic_text import FONT_DIR, fonts_available

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def unicode_tessdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A nyelvi adatok másolata egy „ő”/„ű” betűs mappában, FCT_TESSDATA-ként."""
    source = ROOT / "models" / "tessdata"
    if not (source / "hun.traineddata").is_file():
        pytest.skip("a helyi nyelvi adatok nem érhetők el")
    target = tmp_path / "Győr Kővári ű" / "tessdata"
    shutil.copytree(source, target)
    monkeypatch.setenv("FCT_TESSDATA", str(target))
    return target


def test_ocr_with_unicode_tessdata_dir(unicode_tessdata: Path) -> None:
    """Felismerés ékezetes nyelvi adatmappával (a régi argumentumos átadás itt bukott)."""
    if not fonts_available():
        pytest.skip("a rendszerbetűk nem érhetők el")
    from PIL import Image, ImageDraw, ImageFont

    try:
        engine = create_tesseract_engine()
    except (ProcessingError, InputError):
        pytest.skip("a Tesseract nem érhető el")
    image = Image.new("RGB", (900, 120), "white")
    ImageDraw.Draw(image).text((20, 30), "Holnap találkozunk", fill="black",
                               font=ImageFont.truetype(str(FONT_DIR / "segoeui.ttf"), 48))
    bgr = np.asarray(image)[:, :, ::-1].copy()
    result = engine.recognize(bgr, "hun+eng", OcrConfig())
    assert "találkozunk" in result.text


def test_doctor_lists_languages_from_unicode_dir(unicode_tessdata: Path) -> None:
    """A doctor nyelvlistája ékezetes mappából (a run_probe munkakönyvtárként adja át)."""
    tesseract = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if not Path(tesseract).is_file():
        pytest.skip("a Tesseract nem érhető el")
    output = run_probe([tesseract, "--tessdata-dir", str(unicode_tessdata), "--list-langs"])
    assert {"hun", "eng"} <= set(parse_tesseract_languages(output))
