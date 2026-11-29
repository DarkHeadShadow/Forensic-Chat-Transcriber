"""PaddleOCR-valós integrációs teszt (M4).

Cél:
    A PaddleOCR külön környezetben futó, valódi modelljeivel ellenőrizni a
    munkafolyamat-indítást, a JSON Lines protokollt és az OCR-eredmény alakját.

Felelősség:
    A helyi modellekkel végzett valós felismerés minimális, determinisztikus
    integrációs ellenőrzése; a mérési pontosságot a benchmark értékeli.

Bemenet és kimenet:
    Bemenet a két környezeti változóval megadott Paddle-környezet és modellmappa,
    valamint egy mesterséges magyar szövegminta. Kimenet az eredmény motor-,
    modellhash-, idő- és befoglalóadatainak tesztállítása.

Futtatás:
    A teszt akkor aktív, ha az ``FCT_PADDLE_PYTHON`` és ``FCT_PADDLE_MODELS``
    környezeti változók helyi, telepített környezetre és modellmappára mutatnak.

Korlátozások:
    A kép kizárólag mesterséges, a felismert szöveg pontosságát a benchmark méri;
    a teszt nem kér és nem végez modellletöltést.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from fct_engine.ocr.engine import OcrConfig
from fct_engine.ocr.paddle_engine import PaddleEngine
from synthetic_text import build_dataset


def test_real_paddle_engine_recognizes_synthetic_hungarian_sample() -> None:
    """Valódi PaddleOCR-folyamat indul és visszaadja a modellazonosítókat."""
    python = os.environ.get("FCT_PADDLE_PYTHON")
    models = os.environ.get("FCT_PADDLE_MODELS")
    if not python or not models:
        pytest.skip("A PaddleOCR helyi környezete nincs beállítva.")
    if not Path(python).is_file() or not Path(models).is_dir():
        pytest.skip("A PaddleOCR környezet vagy modellmappa nem érhető el.")

    engine = PaddleEngine(python, Path(models))
    try:
        sample = build_dataset(small=True)[0]
        result = engine.recognize(sample.image, "hun+eng", OcrConfig())
        assert result.info.engine == "paddleocr"
        assert set(result.info.models) == {"det", "rec"}
        assert len(result.info.models["det"]) == 64
        assert len(result.info.models["rec"]) == 64
        assert result.duration_ms >= 0
        assert all(w.box[2] > 0 and w.box[3] > 0 for w in result.words)
        if sys.platform == "win32":
            assert engine.peak_working_set_mb is not None
            assert engine.peak_working_set_mb > 0
    finally:
        engine.close()
