"""Tesseract OCR-adapter (M4 baseline), parancssoron keresztül.

Cél:
    A plan.md 14. szakasza szerinti kötelező első hagyományos OCR-motor:
    Tesseract 5 (LSTM), ``hun`` és ``eng`` nyelvi adattal, helyben, hálózat
    nélkül.

Működés:
    - A képet PNG-ként a **stdin**-en adjuk át (nem kell ideiglenes fájl, és
      a bemenet nem fájlnév – nincs útvonal-értelmezés).
    - A szavankénti eredményt a ``-c tessedit_create_tsv=1`` paraméterrel
      kérjük. (A ``tsv`` konfigurációs fájlnév helyett: azt a Tesseract a
      nyelvi adatmappa ``configs/`` almappájában keresné, egyedi
      ``--tessdata-dir`` mellett nem találja, és csendben sima szöveget adna –
      M4 mérés során talált hiba.)
    - Shell nélkül, argumentumlistával, időkorláttal (plan.md 8. szakasz).

Integritás (plan.md 8.: modellhash):
    A használt ``<nyelv>.traineddata`` fájlok SHA-256 lenyomatát minden
    eredményhez rögzítjük. Ha a profil rögzített (pinned) lenyomatot ad, az
    eltérő modell hibát okoz (``ocr_model_hash_mismatch``) – így két gépen
    nem futhat észrevétlenül eltérő modell.

Korlátozások:
    A Tesseract bizonyossága (0–100) kalibrálatlan; csak Tesseract-
    eredmények között hasonlítható.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

import cv2
import numpy as np

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.hashing import hash_file
from fct_engine.external_tools import make_locator
from fct_engine.ocr.engine import EngineInfo, OcrConfig, OcrResult, OcrWord
from fct_engine.selection.metrics import BgrImage

#: Egy felismerés felső időkorlátja másodpercben. Egy buborék-régió normál
#: esetben < 1 s; a korlát a rendellenes bemenetek ellen véd.
RECOGNIZE_TIMEOUT_S = 60.0

#: Az elfogadott nyelvkód-minta (Tesseract: kisbetű, szám, aláhúzás).
LANG_RE = re.compile(r"^[a-z0-9_]+(\+[a-z0-9_]+)*$")

#: Nyelvi modell betöltési hibájára utaló Tesseract-üzenetek.
LOAD_FAILURE_RE = re.compile(
    r"Failed loading language|Could not initialize tesseract|Error opening data file|"
    r"couldn't load any languages", re.IGNORECASE)

#: A Tesseract-adatmappát felülíró környezeti változó (a doctorral közös).
TESSDATA_ENV = "FCT_TESSDATA"


def parse_tsv(text: str) -> tuple[tuple[OcrWord, ...], str]:
    """Feldolgozza a Tesseract TSV-kimenetét.

    Oszlopok: level, page_num, block_num, par_num, line_num, word_num, left,
    top, width, height, conf, text. Csak a szószintű (level = 5), nem üres
    sorokat vesszük. A sorrendet a (blokk, bekezdés, sor) kulcs adja; a
    szöveget soronként szóközzel, a sorokat sortöréssel fűzzük.

    Args:
        text: A TSV kimenet.

    Returns:
        (szavak, teljes szöveg).
    """
    words: list[OcrWord] = []
    line_keys: dict[tuple[int, int, int], int] = {}
    lines: dict[int, list[str]] = {}
    for raw in text.splitlines()[1:]:
        cols = raw.split("\t")
        if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
            continue
        key = (int(cols[2]), int(cols[3]), int(cols[4]))
        line = line_keys.setdefault(key, len(line_keys))
        conf = float(cols[10])
        words.append(OcrWord(
            text=cols[11],
            box=(int(cols[6]), int(cols[7]), int(cols[8]), int(cols[9])),
            confidence=conf if conf >= 0 else None,
            line=line,
        ))
        lines.setdefault(line, []).append(cols[11])
    full = "\n".join(" ".join(lines[i]) for i in sorted(lines))
    return tuple(words), full



def tessdata_args() -> list[str]:
    """A nyelvi adatmappa argumentuma: mindig ``--tessdata-dir .``, a mappa a munkakönyvtár.

    A Windows-os Tesseract a parancssori argumentumokat ANSI-kódlapra alakítja,
    így egy ``ő``/``ű`` betűs útvonal (pl. „Győr”, „Kővári” felhasználónév vagy
    mappa) ``o``/``u``-ra torzul, és a nyelvi adat nem található (M8, alpha
    telepítési teszt). A munkakönyvtár viszont Unicode, ezért a mappát
    munkakönyvtárként adjuk át, az argumentum pedig tiszta ASCII ``.``.

    Returns:
        Az argumentumlista-részlet; a hívó a mappát ``cwd``-ként adja át.
    """
    return ["--tessdata-dir", "."]

class TesseractEngine:
    """Tesseract OCR-motor parancssoron keresztül."""

    def __init__(self, executable: str, tessdata_dir: Path | None = None,
                 model_pins: Mapping[str, str] | None = None) -> None:
        """Létrehozza az adaptert, és lekérdezi a verziót.

        Args:
            executable: A ``tesseract`` futtatható állomány útvonala.
            tessdata_dir: Egyedi nyelvi adatmappa (``None``: a telepítés sajátja).
            model_pins: Nyelvkód → elvárt SHA-256 (opcionális rögzítés).

        Raises:
            ProcessingError: A Tesseract nem indítható.
        """
        self.executable = executable
        self.tessdata_dir = tessdata_dir
        self.model_pins = dict(model_pins or {})
        self._version = self._query_version()
        self._model_cache: dict[str, str] = {}

    def _base_args(self) -> list[str]:
        """A közös argumentumok (nyelvi adatmappa, ha van – lásd :func:`tessdata_args`)."""
        args = [self.executable]
        if self.tessdata_dir is not None:
            args += tessdata_args()
        return args

    def _cwd(self) -> str | None:
        """A Tesseract munkakönyvtára: a nyelvi adatmappa (lásd :func:`tessdata_args`)."""
        return str(self.tessdata_dir) if self.tessdata_dir is not None else None

    def _query_version(self) -> str:
        """A Tesseract verziója (a ``--version`` első sora alapján)."""
        try:
            out = subprocess.run(  # noqa: S603 - rögzített argumentumlista, shell nélkül
                [self.executable, "--version"], capture_output=True, encoding="utf-8",
                errors="replace", timeout=30, check=False, stdin=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise ProcessingError("ocr_engine_start_failed", "A Tesseract nem indítható.",
                                  {"error": str(exc)}) from exc
        match = re.search(r"tesseract\s+v?([\w.\-]+)", out.stdout + out.stderr)
        if match is None:
            raise ProcessingError("ocr_engine_version_unknown",
                                  "A Tesseract verziója nem állapítható meg.")
        return match.group(1)

    def _model_path(self, lang: str) -> Path:
        """Egy nyelv traineddata fájljának útvonala."""
        if self.tessdata_dir is not None:
            return self.tessdata_dir / f"{lang}.traineddata"
        return Path(self.executable).parent / "tessdata" / f"{lang}.traineddata"

    def info(self, languages: str) -> EngineInfo:
        """Motorverzió és a nyelvi modellek SHA-256 lenyomata (ellenőrzéssel).

        Raises:
            InputError: Érvénytelen nyelvkód, vagy hiányzó nyelvi adat.
            ProcessingError: A rögzített modell-lenyomat eltér.
        """
        if not LANG_RE.match(languages):
            raise InputError("ocr_language_invalid", "Érvénytelen nyelvkód.",
                             {"languages": languages})
        models: dict[str, str] = {}
        for lang in languages.split("+"):
            if lang not in self._model_cache:
                path = self._model_path(lang)
                if not path.is_file():
                    raise InputError("ocr_language_missing", "Hiányzó nyelvi adat.",
                                     {"language": lang, "path": str(path)})
                self._model_cache[lang] = hash_file(path).sha256
            digest = self._model_cache[lang]
            pinned = self.model_pins.get(lang)
            if pinned is not None and pinned != digest:
                raise ProcessingError(
                    "ocr_model_hash_mismatch",
                    "A nyelvi modell lenyomata eltér a profilban rögzítettől.",
                    {"language": lang, "expected": pinned, "actual": digest},
                )
            models[lang] = digest
        return EngineInfo("tesseract", self._version, models)

    def recognize(self, image: BgrImage, languages: str, config: OcrConfig) -> OcrResult:
        """Felismerés egy képen (lásd :class:`OcrEngine`).

        Raises:
            InputError / ProcessingError: lásd :meth:`info`; a Tesseract hibás
                kilépése vagy időtúllépése ``ocr_engine_failed`` /
                ``ocr_timeout`` hibát ad (pl. sérült modellfájl esetén).
        """
        info = self.info(languages)
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ProcessingError("png_encode_failed", "A kép nem kódolható PNG-be.")
        args = self._base_args() + [
            "stdin", "stdout", "-l", languages,
            "--oem", str(config.engine_mode), "--psm", str(config.page_segmentation),
            "-c", "tessedit_create_tsv=1",
        ]
        started = time.perf_counter()
        try:
            out = subprocess.run(  # noqa: S603 - rögzített argumentumlista, shell nélkül
                args, input=np.asarray(png).tobytes(), capture_output=True,
                timeout=RECOGNIZE_TIMEOUT_S, check=False, cwd=self._cwd(),
                # Egy szálon fusson: a párhuzamosítást mi végezzük (plan.md 3.:
                # 2 OCR worker); a Tesseract saját OpenMP-szálai túlterhelnék a CPU-t.
                env={**os.environ, "OMP_THREAD_LIMIT": "1"},
            )
        except subprocess.TimeoutExpired as exc:
            raise ProcessingError("ocr_timeout", "A Tesseract időtúllépéssel leállt.") from exc
        except OSError as exc:
            raise ProcessingError("ocr_engine_start_failed", "A Tesseract nem indítható.",
                                  {"error": str(exc)}) from exc
        duration = round((time.perf_counter() - started) * 1000)
        if out.returncode != 0:
            message = out.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ProcessingError("ocr_engine_failed", "A Tesseract hibával leállt.",
                                  {"returncode": out.returncode,
                                   "stderr": message[-1] if message else None})
        # Csendes nyelvkiesés elleni védelem: sérült modellfájlnál a Tesseract
        # a nyelvet kihagyja, a többivel fut tovább, és 0-s kóddal lép ki
        # (M4 mérés során talált viselkedés) – ez ékezetek nélküli „sikeres”
        # eredményt adna. A betöltési hibát ezért strukturált hibává alakítjuk.
        stderr = out.stderr.decode("utf-8", "replace")
        if LOAD_FAILURE_RE.search(stderr):
            raise ProcessingError("ocr_engine_failed",
                                  "A Tesseract nem tudta betölteni a nyelvi modellt.",
                                  {"stderr": stderr.strip().splitlines()[-1]})
        words, text = parse_tsv(out.stdout.decode("utf-8", "replace"))
        confs = [w.confidence for w in words if w.confidence is not None]
        return OcrResult(
            text=text, words=words, confidence=(sum(confs) / len(confs)) if confs else None,
            info=info, languages=languages, config=config, duration_ms=duration,
        )


def create_tesseract_engine(model_pins: Mapping[str, str] | None = None) -> TesseractEngine:
    """A rendszeren elérhető Tesseractra épülő motor.

    Program: ``FCT_TESSERACT``, PATH vagy ismert hely; nyelvi adat:
    ``FCT_TESSDATA`` vagy a telepítés sajátja.

    Raises:
        ProcessingError: A Tesseract nem található.
    """
    path = make_locator()("tesseract")
    if path is None:
        raise ProcessingError("ocr_engine_missing",
                              "A Tesseract nem található. Futtasd: python -m fct_engine doctor")
    tessdata = os.environ.get(TESSDATA_ENV)
    return TesseractEngine(path, Path(tessdata) if tessdata else None, model_pins)
