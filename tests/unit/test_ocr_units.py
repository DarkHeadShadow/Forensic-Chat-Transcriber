"""OCR-segédmodulok egységtesztjei (motor nélkül).

Ellenőrzött követelmények (plan.md 6.4, 10., 14.):
    - CER/WER Unicode NFC-vel, nyers és normalizált összevetés külön;
      hibakategóriák (ékezet, szám, írásjel, kis-/nagybetű, kihagyás, betoldás);
      üres elvárt eredménynél a kitalált szöveg külön számolva.
    - Előfeldolgozás: az eredeti kivágás változatlan; a változatok
      determinisztikusak (azonos lenyomat); polaritás-normalizálás; a
      szódobozok visszavetítése; ismeretlen változat hiba.
    - Tesseract TSV-feldolgozás; OCR-beállítás ellenőrzése; a profilban
      rögzített modell-lenyomat egyezik a telepített modellel.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

from fct_engine.errors import InputError
from fct_engine.evidence.hashing import hash_file
from fct_engine.ocr.config import OcrSettings, ocr_settings_from_mapping
from fct_engine.ocr.metrics import align, normalize, score_text
from fct_engine.ocr.preprocess import find_pictographs, prepare
from fct_engine.ocr.tesseract import parse_tsv
from fct_engine.profile import load_profile


def test_cer_and_categories() -> None:
    """Ismert hibák helyes számlálása és kategorizálása."""
    score = score_text("Árvíz 12:41", "Arviz 12:4l")
    assert score.chars == 11 and score.char_errors == 3
    assert score.categories == {"accent": 2, "digit": 1}
    assert score.accented == 2 and score.accented_correct == 0
    assert score.words == 2 and score.word_errors == 2


def test_nfc_equivalence() -> None:
    """Az összetett és előre komponált ő azonosnak számít (NFC)."""
    composed = "ő"
    decomposed = "ő"
    assert score_text(composed, decomposed).char_errors == 0


def test_normalized_dashes_and_spaces() -> None:
    """A normalizált összevetés a gondolatjel- és szóközváltozatokat egységesíti."""
    assert score_text("5 – ok", "5 -  ok").char_errors > 0
    assert score_text("5 – ok", "5 -  ok", normalized=True).char_errors == 0
    assert normalize("a—b") == "a-b"


def test_empty_reference_counts_invention() -> None:
    """Üres elvárt eredménynél a kitalált szöveg külön számlálódik, nem rejtett."""
    score = score_text("", "KN")
    assert (score.empty_expected, score.empty_violations, score.chars) == (1, 1, 0)
    assert score.categories["invented_text"] == 2


def test_alignment_operations() -> None:
    """Az igazítás kihagyást és betoldást is jelöl."""
    assert align(list("abc"), list("ac")) == [("a", "a"), ("b", None), ("c", "c")]
    assert align(list("ac"), list("abc")) == [("a", "a"), (None, "b"), ("c", "c")]


def _text_image(invert: bool = False) -> np.ndarray:
    """Egyszerű „szöveg” kép (sötét csíkok világos alapon)."""
    image = np.full((40, 120, 3), 235, np.uint8)
    image[15:25, 10:110:6] = 20
    return 255 - image if invert else image


def test_original_variant_unchanged_and_deterministic() -> None:
    """Az eredeti változat bájtra az eredeti; a változatok determinisztikusak."""
    image = _text_image()
    before = image.copy()
    original = prepare(image, "original")
    assert np.array_equal(original.image, before) and np.array_equal(image, before)
    first, second = prepare(image, "gray_norm_up2"), prepare(image, "gray_norm_up2")
    assert first.derived_sha256 == second.derived_sha256 != ""
    assert first.params["steps"][0] == "mask_pictographs"  # type: ignore[index]


def test_polarity_normalization() -> None:
    """Világos szöveg sötét alapon invertálódik (sötét szöveg világos alapon)."""
    light = prepare(_text_image(invert=True), "gray_norm")
    assert light.params["inverted"] is True
    assert np.median(light.image) > 200


def test_box_mapping_back_to_crop() -> None:
    """A nagyított, kerettel ellátott képen mért doboz visszavetítése."""
    prepared = prepare(_text_image(), "gray_norm_up2")
    assert prepared.to_crop((10 + 40, 10 + 20, 60, 30)) == (20, 10, 30, 15)


def test_unknown_variant_rejected() -> None:
    """Ismeretlen előfeldolgozási változat hiba."""
    with pytest.raises(InputError):
        prepare(_text_image(), "nincs_ilyen")


def test_colourful_blob_is_pictograph_but_text_is_not() -> None:
    """Telített, színes folt piktogram; színtelen szöveg nem."""
    image = _text_image()
    assert find_pictographs(image) == []
    image[8:32, 60:84] = (0, 200, 255)  # sárga „emoji”
    boxes = find_pictographs(image)
    assert len(boxes) == 1 and boxes[0][0] <= 60 and boxes[0][2] >= 20


def test_parse_tsv() -> None:
    """A Tesseract TSV-ből szavak, sorok és teljes szöveg."""
    header = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth" \
             "\theight\tconf\ttext"
    rows = [
        "5\t1\t1\t1\t1\t1\t10\t5\t40\t12\t96.5\tÁrvíz",
        "5\t1\t1\t1\t1\t2\t55\t5\t30\t12\t91\ttűrő",
        "5\t1\t1\t1\t2\t1\t10\t25\t20\t12\t-1\t12:41",
        "4\t1\t1\t1\t2\t0\t10\t25\t20\t12\t-1\t",
    ]
    words, text = parse_tsv("\n".join([header, *rows]))
    assert text == "Árvíz tűrő\n12:41"
    assert [w.line for w in words] == [0, 0, 1]
    assert words[2].confidence is None and words[0].box == (10, 5, 40, 12)


@pytest.mark.parametrize(
    ("data", "code"),
    [({"engine": "paddle"}, "ocr_config_invalid"),
     ({"engine": "paddleocr", "model_sha256": {"hun": "a" * 64}, "languages": "hun"},
      "ocr_config_invalid"),
     ({"languages": "hun;rm -rf"}, "ocr_config_invalid"),
     ({"variants": ["nincs"]}, "ocr_config_invalid"),
     ({"psm": {"body": 6}}, "ocr_config_invalid"),
     ({"extra": 1}, "ocr_config_unknown_key"),
     ({"model_sha256": {"hun": "rovid"}}, "ocr_config_invalid")],
)
def test_ocr_settings_validation(data: dict[str, object], code: str) -> None:
    """Az OCR-beállítás szigorúan ellenőrzött (a nyelvkód parancssorba kerül!)."""
    with pytest.raises(InputError) as info:
        ocr_settings_from_mapping(data)
    assert info.value.code == code


def test_language_override() -> None:
    """A ``--lang`` felülírás csak a nyelvet változtatja."""
    changed = OcrSettings(model_sha256={"hun": "a" * 64, "eng": "b" * 64})
    changed = changed.with_languages("hun")
    assert changed.languages == "hun" and changed.variants == OcrSettings().variants
    assert changed.sha256 != OcrSettings().sha256


def test_paddle_settings_accept_role_pins() -> None:
    """A PaddleOCR-konfiguráció a detektáló és felismerő modell lenyomatát fogadja."""
    settings = ocr_settings_from_mapping(
        {"engine": "paddleocr", "model_sha256": {"det": "a" * 64, "rec": "b" * 64}})
    assert settings.engine == "paddleocr"
    assert set(settings.model_sha256) == {"det", "rec"}


def test_profile_model_pins_match_installed_models() -> None:
    """A profilban rögzített modell-lenyomat egyezik a telepített nyelvi adattal."""
    tessdata = os.environ.get("FCT_TESSDATA")
    if not tessdata:
        pytest.skip("FCT_TESSDATA nincs beállítva")
    pins = load_profile("signal-android").ocr.model_sha256
    for lang, expected in pins.items():
        assert hash_file(Path(tessdata) / f"{lang}.traineddata").sha256 == expected
