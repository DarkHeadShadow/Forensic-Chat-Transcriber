"""M10 integráció: a valódi MiniCPM-OCR modell a helyi Ollamán (mock nélkül).

Ellenőrzött követelmények (plan.md M10, 14. szakasz: „Mock csak unit teszthez,
valós integrációs teszt kötelező”):
    - a helyi futtató és a modell azonosítása (verzió, lenyomat);
    - olvasható magyar kivágás felolvasása elfogadható hibával;
    - determinizmus: ugyanarra a képre ugyanaz a kimenet (temperature 0, seed);
    - üres kivágásra adott kitalált szöveg a gyanújelzést megkapja.

Előfeltételek:
    Futó helyi Ollama (``127.0.0.1:11434``) a ``hf.co/openbmb/MiniCPM-OCR-1.0-gguf``
    modellel; hiányában skip. A teszt modellt NEM tölt le.
"""

from __future__ import annotations

import numpy as np
import pytest

from fct_engine.ai.guards import assess
from fct_engine.ai.minicpm import PROMPT, AiSettings, MiniCpmOcrEngine
from fct_engine.errors import FctError
from fct_engine.ocr.metrics import score_text
from synthetic_text import build_dataset, fonts_available


@pytest.fixture(scope="module")
def engine() -> MiniCpmOcrEngine:
    """A valódi adapter; elérhetetlen futtatónál vagy modellnél skip."""
    engine = MiniCpmOcrEngine(AiSettings(timeout_s=180))
    try:
        engine.info()
    except FctError as error:
        pytest.skip(f"A helyi MiniCPM-OCR nem érhető el ({error.code})")
    return engine


def test_runtime_identified(engine: MiniCpmOcrEngine) -> None:
    """A futtató verziója és a modell SHA-256 lenyomata ismert."""
    info = engine.info()
    digest = info.models[engine.settings.model]
    assert info.version.startswith("ollama ")
    assert len(digest) == 64 and int(digest, 16) >= 0


def test_reads_hungarian_crop_deterministically(engine: MiniCpmOcrEngine) -> None:
    """Olvasható, ékezetes buborék: kis hiba, és két futás azonos kimenetet ad."""
    if not fonts_available():
        pytest.skip("A rendszerbetűk nem érhetők el")
    sample = next(s for s in build_dataset(small=True)
                  if s.category == "dates" and not s.degraded)
    first = engine.suggest(sample.image)
    second = engine.suggest(sample.image)
    assert first.text == second.text
    assert first.input_sha256 == second.input_sha256
    assert score_text(sample.reference, first.text).cer < 0.2


def test_blank_crop_output_is_flagged_or_empty(engine: MiniCpmOcrEngine) -> None:
    """Üres (egyszínű) kivágás: a kimenet üres, vagy gyanújelzést kap."""
    blank = np.full((80, 400, 3), 235, dtype=np.uint8)
    out = engine.suggest(blank)
    flags = assess(out.text, truncated=out.truncated, prompt=PROMPT, baseline_text="")
    assert not out.text or "text_where_ocr_empty" in flags
