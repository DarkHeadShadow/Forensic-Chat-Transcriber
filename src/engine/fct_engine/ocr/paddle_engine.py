"""PaddleOCR-adapter (összehasonlító hagyományos OCR-jelölt, plan.md 14.).

Cél:
    A PaddleOCR (PP-OCRv6) bekötése ugyanarra a semleges ``OcrEngine``
    interfészre, mint a Tesseract, hogy ugyanazon ground truth-on összevethető
    legyen; választható motorként is használható (felhasználói beállítás).

Felépítés:
    A PaddleOCR külön virtuális környezetben (``.venv-paddle``) fut, egy
    tartósan futó munkafolyamatban (``ocr/paddle_worker.py``), mert a
    modellbetöltés drága (≈ 2–3 s), és a függőségei ütköznének a motoréval.
    Kommunikáció: UTF-8 JSON Lines a stdin/stdout-on; egy kérés egyszerre
    (zárral sorosítva, a folyamat belül maga is párhuzamos).

Offline és integritás:
    - Csak a megadott helyi modellmappák; a munkafolyamat környezetében a
      modellforrás-ellenőrzés ki van kapcsolva, a hálózat érvénytelen proxyval
      elérhetetlen – így egy esetleges letöltési kísérlet hibát okozna, nem
      csendes letöltést.
    - Az inference súlyfájl, modellleírás és konfiguráció SHA-256 lenyomata
      minden eredményhez rögzül; a profil rögzítheti (pin).

Korlátozások:
    - A PaddleOCR soronként ad eredményt (szavanként nem); a „szó” itt sor.
    - A pontszám (0–1) 100-zal szorozva kerül a közös mezőbe; ez NEM
      kalibrált, és a Tesseract bizonyosságával közvetlenül nem hasonlítható.
    - Lassabb (≈ 1–2 s / kép CPU-n, oneDNN nélkül), lásd ``paddle_worker.py``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import queue
import subprocess
import threading
import time
from collections.abc import Mapping
from pathlib import Path

import cv2
import numpy as np

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.hashing import hash_file
from fct_engine.ocr.engine import EngineInfo, OcrConfig, OcrResult, OcrWord
from fct_engine.selection.metrics import BgrImage

#: A munkafolyamat indulásának (modellbetöltés) felső időkorlátja.
STARTUP_TIMEOUT_S = 180.0

#: Egy kép felismerésének felső időkorlátja.
RECOGNIZE_TIMEOUT_S = 120.0

#: A használt modellek (szerep → mappanév).
MODELS = {"det": "PP-OCRv6_medium_det", "rec": "PP-OCRv6_medium_rec"}

#: Környezeti változók: a PaddleOCR értelmezője és a modellek gyökérmappája.
PYTHON_ENV = "FCT_PADDLE_PYTHON"
MODELS_ENV = "FCT_PADDLE_MODELS"

#: A hálózatot szándékosan elérhetetlenné tevő proxy (offline kikényszerítés).
OFFLINE_PROXY = "http://127.0.0.1:9"


class PaddleEngine:
    """PaddleOCR-motor egy tartós munkafolyamaton keresztül."""

    def __init__(self, python: str, models_dir: Path,
                 model_pins: Mapping[str, str] | None = None) -> None:
        """Létrehozza az adaptert (a munkafolyamat első használatkor indul).

        Args:
            python: A ``.venv-paddle`` értelmezőjének útvonala.
            models_dir: A ``PP-OCRv6_medium_det`` / ``_rec`` mappák szülője.
            model_pins: Szerep (``det``/``rec``) → elvárt SHA-256.

        Raises:
            InputError: Hiányzó értelmező vagy modellmappa.
        """
        if not Path(python).is_file():
            raise InputError("ocr_engine_missing", "A PaddleOCR értelmezője nem található.",
                             {"python": python})
        self.python = python
        self.models_dir = models_dir
        self.model_pins = dict(model_pins or {})
        self._models = self._hash_models()
        self._proc: subprocess.Popen[bytes] | None = None
        self._lines: queue.Queue[bytes] = queue.Queue()
        self._lock = threading.Lock()
        self._next_id = 0
        self._versions: dict[str, str] = {}
        self._peak_working_set_mb: float | None = None

    def _hash_models(self) -> dict[str, str]:
        """A modellfájlok lenyomata, rögzítés-ellenőrzéssel.

        Raises:
            InputError: Hiányzó modellfájl.
            ProcessingError: A rögzített lenyomat eltér.
        """
        models: dict[str, str] = {}
        for role, name in MODELS.items():
            parts = []
            for file in ("inference.pdiparams", "inference.json", "inference.yml"):
                path = self.models_dir / name / file
                if not path.is_file():
                    raise InputError("ocr_language_missing", "Hiányzó PaddleOCR-modellfájl.",
                                     {"path": str(path)})
                parts.append(hash_file(path).sha256)
            # A szerepenkénti lenyomat mindhárom fájl hashének összefűzéséből
            # képzett SHA-256; így a konfiguráció megváltozása is kimutatható.
            models[role] = hashlib.sha256("+".join(parts).encode("ascii")).hexdigest()
            pinned = self.model_pins.get(role)
            if pinned is not None and pinned != models[role]:
                raise ProcessingError("ocr_model_hash_mismatch",
                                      "A PaddleOCR-modell lenyomata eltér a rögzítettől.",
                                      {"role": role, "expected": pinned,
                                       "actual": models[role]})
        return models

    def _start(self) -> None:
        """A munkafolyamat indítása és a „ready” üzenet megvárása."""
        worker = Path(__file__).with_name("paddle_worker.py")
        env = {**os.environ,
               "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
               "HTTP_PROXY": OFFLINE_PROXY, "HTTPS_PROXY": OFFLINE_PROXY, "NO_PROXY": "",
               "PYTHONIOENCODING": "utf-8"}
        args = [self.python, str(worker),
                "--det-dir", str(self.models_dir / MODELS["det"]),
                "--rec-dir", str(self.models_dir / MODELS["rec"])]
        try:
            self._proc = subprocess.Popen(  # noqa: S603 - rögzített argumentumlista, shell nélkül
                # Az örökölt stderr megőrzi a Paddle indítási hibák diagnosztikáját;
                # a JSON Lines protokoll stdouton marad elkülönítve.
                args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None,
                env=env,
            )
        except OSError as exc:
            raise ProcessingError("ocr_engine_start_failed", "A PaddleOCR nem indítható.",
                                  {"error": str(exc)}) from exc
        stdout = self._proc.stdout
        assert stdout is not None  # noqa: S101 - PIPE-pal indítva mindig létezik
        threading.Thread(target=self._reader, args=(stdout,), daemon=True).start()
        ready = self._read(STARTUP_TIMEOUT_S)
        if not ready.get("ready"):
            raise ProcessingError("ocr_engine_start_failed", "A PaddleOCR nem indult el.")
        self._versions = {"paddleocr": str(ready.get("paddleocr")),
                          "paddle": str(ready.get("paddle"))}

    def _reader(self, stream: object) -> None:
        """Háttérszál: a munkafolyamat sorait sorba teszi (időkorlátos olvasáshoz)."""
        for line in stream:  # type: ignore[attr-defined]
            self._lines.put(line)
        self._lines.put(b"")

    def _read(self, timeout: float) -> dict[str, object]:
        """Egy JSON válasz beolvasása időkorláttal."""
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty as exc:
            self.close()
            raise ProcessingError("ocr_timeout", "A PaddleOCR időtúllépéssel leállt.") from exc
        if not line:
            self.close()
            raise ProcessingError("ocr_engine_failed", "A PaddleOCR munkafolyamat leállt.")
        data = json.loads(line.decode("utf-8"))
        if not isinstance(data, dict):
            raise ProcessingError("ocr_engine_failed", "Érvénytelen PaddleOCR-válasz.")
        return data

    def info(self, languages: str) -> EngineInfo:
        """Motor, verzió és modell-lenyomatok (a verzióhoz a folyamat elindul)."""
        if self._proc is None:
            with self._lock:
                if self._proc is None:
                    self._start()
        version = f"paddleocr-{self._versions.get('paddleocr')}+paddle-" \
                  f"{self._versions.get('paddle')}"
        return EngineInfo("paddleocr", version, dict(self._models))

    @property
    def peak_working_set_mb(self) -> float | None:
        """Az OCR-folyamat és alfolyamatai eddig mért memória-csúcsa MiB-ban."""
        return self._peak_working_set_mb

    def recognize(self, image: BgrImage, languages: str, config: OcrConfig) -> OcrResult:
        """Felismerés (lásd :class:`OcrEngine`); a PSM/OEM itt nem értelmezett."""
        info = self.info(languages)
        ok, png = cv2.imencode(".png", image)
        if not ok:
            raise ProcessingError("png_encode_failed", "A kép nem kódolható PNG-be.")
        payload = base64.b64encode(np.asarray(png).tobytes()).decode("ascii")
        started = time.perf_counter()
        with self._lock:
            assert self._proc is not None and self._proc.stdin is not None  # noqa: S101
            self._next_id += 1
            rid = self._next_id
            try:
                self._proc.stdin.write((json.dumps({"id": rid, "png_b64": payload})
                                        + "\n").encode("utf-8"))
                self._proc.stdin.flush()
            except OSError as exc:
                raise ProcessingError("ocr_engine_failed", "A PaddleOCR nem fogadja a kérést.",
                                      {"error": str(exc)}) from exc
            reply = self._read(RECOGNIZE_TIMEOUT_S)
        if reply.get("id") != rid or "error" in reply:
            raise ProcessingError("ocr_engine_failed", "A PaddleOCR hibát jelzett.",
                                  {"error": reply.get("error")})
        peak_memory = reply.get("peak_working_set_mb")
        if peak_memory is not None:
            if (not isinstance(peak_memory, (int, float)) or isinstance(peak_memory, bool)
                    or not math.isfinite(peak_memory) or peak_memory < 0):
                raise ProcessingError("ocr_engine_failed",
                                      "Érvénytelen PaddleOCR-memóriaadat.")
            if (self._peak_working_set_mb is None
                    or peak_memory > self._peak_working_set_mb):
                self._peak_working_set_mb = float(peak_memory)
        lines = reply.get("lines")
        if lines is None:
            lines = []
        if not isinstance(lines, list):
            raise ProcessingError("ocr_engine_failed", "Érvénytelen PaddleOCR-sorlista.")
        words: list[OcrWord] = []
        for index, line in enumerate(lines):
            if not isinstance(line, dict):
                raise ProcessingError("ocr_engine_failed", "Érvénytelen PaddleOCR-sor.")
            box, text, score = line.get("box"), line.get("text"), line.get("score")
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(value) is not int for value in box)
                    or box[2] <= 0 or box[3] <= 0
                    or not isinstance(text, str)
                    or not isinstance(score, (int, float)) or isinstance(score, bool)
                    or not math.isfinite(score) or not 0 <= score <= 1):
                raise ProcessingError("ocr_engine_failed", "Érvénytelen PaddleOCR-soradat.")
            x, y, w, h = box
            words.append(OcrWord(text, (x, y, w, h), float(score) * 100, index))
        text = "\n".join(w.text for w in words)
        confs = [w.confidence for w in words if w.confidence is not None]
        return OcrResult(text, tuple(words), (sum(confs) / len(confs)) if confs else None,
                         info, languages, config,
                         round((time.perf_counter() - started) * 1000))

    def close(self) -> None:
        """A munkafolyamat leállítása."""
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
            proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()


def create_paddle_engine(model_pins: Mapping[str, str] | None = None) -> PaddleEngine:
    """A ``FCT_PADDLE_PYTHON`` / ``FCT_PADDLE_MODELS`` szerinti PaddleOCR-motor.

    Raises:
        InputError: Ha a környezeti változók nincsenek beállítva.
    """
    python = os.environ.get(PYTHON_ENV)
    models = os.environ.get(MODELS_ENV)
    if not python or not models:
        raise InputError("ocr_engine_missing",
                         "A PaddleOCR nincs beállítva (FCT_PADDLE_PYTHON, FCT_PADDLE_MODELS).")
    return PaddleEngine(python, Path(models), model_pins)
