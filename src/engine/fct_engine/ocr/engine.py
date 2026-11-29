"""Semleges OCR-interfész (motorfüggetlen szerződés).

Cél:
    A plan.md 6.4 szakasza: ``OcrEngine`` protokoll
    ``recognize(image, languages, config) -> OcrResult``; az eredmény szöveg,
    szavankénti befoglalók, nullable bizonyosság, motor/modell/verzió/hash,
    futásidő és előfeldolgozás.

Felelősség:
    Csak adatszerkezetek és a szerződés. Konkrét motor: ``ocr/tesseract.py``
    (M4 baseline). Generatív AI-modell (pl. MiniCPM) az M10 AI kapuig NEM
    köthető be (plan.md 14. szakasz).

Korlátozások:
    - A bizonyosság motoronként eltérő, kalibrálatlan skálájú; különböző
      motorok értékei közvetlenül NEM hasonlíthatók össze (plan.md 6.4).
    - Az eredmény nyers: semmilyen helyesírási vagy szótári javítás nem
      történik rajta, és nem írja felül a korábbi megfigyelést.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from fct_engine.layout.model import Box
from fct_engine.selection.metrics import BgrImage


@dataclass(frozen=True)
class OcrConfig:
    """Egy felismerés beállításai.

    Attributes:
        page_segmentation: Oldalszegmentálási mód (Tesseract PSM: 6 = egységes
            szövegblokk, 7 = egyetlen sor). Régiófajtánként a profil adja meg.
        engine_mode: Motor-mód (Tesseract OEM: 1 = csak LSTM).
    """

    page_segmentation: int = 6
    engine_mode: int = 1


@dataclass(frozen=True)
class OcrWord:
    """Egy felismert szó.

    Attributes:
        text: A szó nyers szövege (Unicode).
        box: Befoglaló a felismert képen belül (pixel).
        confidence: Motorspecifikus bizonyosság, vagy ``None``.
        line: Sor-azonosító a motor kimenetén belül (sorrend-helyreállításhoz).
    """

    text: str
    box: Box
    confidence: float | None
    line: int


@dataclass(frozen=True)
class EngineInfo:
    """A motor és a használt modellek azonosítói (auditálható, reprodukálható).

    Attributes:
        engine: A motor neve (pl. ``"tesseract"``).
        version: A motor verziója (pl. ``"5.5.3.20260724"``).
        models: Nyelvkód → modellfájl SHA-256.
    """

    engine: str
    version: str
    models: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class OcrResult:
    """Egy felismerés eredménye.

    Attributes:
        text: A teljes nyers szöveg (a sorok sortöréssel elválasztva).
        words: A szavak befoglalóval és bizonyossággal.
        confidence: Átlagos szóbizonyosság (motorspecifikus), vagy ``None``.
        info: Motor, verzió, modell-hash.
        languages: A használt nyelvek (pl. ``"hun+eng"``).
        config: A használt beállítás.
        duration_ms: Futásidő ezredmásodpercben.
    """

    text: str
    words: tuple[OcrWord, ...]
    confidence: float | None
    info: EngineInfo
    languages: str
    config: OcrConfig
    duration_ms: int


class OcrEngine(Protocol):
    """Az OCR-motorok közös szerződése."""

    def info(self, languages: str) -> EngineInfo:
        """A motor és a megadott nyelvek modelljeinek azonosítói."""
        ...

    def recognize(self, image: BgrImage, languages: str, config: OcrConfig) -> OcrResult:
        """Felismeri a képen lévő szöveget.

        Args:
            image: BGR vagy szürkeárnyalatos kép (nem módosítható).
            languages: Nyelvkódok ``+``-szal (pl. ``"hun+eng"``).
            config: Beállítás.

        Returns:
            Az eredmény (üres szöveg is érvényes eredmény).
        """
        ...
