"""PaddleOCR-adapter egységtesztjei, hálózat és modellmotor nélkül.

Cél:
    A helyi inference-fájlok meglétének és szerepenkénti hash-rögzítésének
    ellenőrzése a Paddle-folyamat elindítása nélkül.

Felelősség:
    A modellhash-ellenőrzés és a CLI motorválasztó argumentumainak tesztelése,
    Paddle-függőség importálása és hálózati művelet nélkül.

Bemenet és kimenet:
    Bemenet kizárólag ideiglenes, mesterséges modellfájl és parszerelt
    parancssor; a kimenet tesztállítás, ügyadatot és tartós fájlt nem készít.

Korlátozások:
    A fájlok mesterséges tartalmúak; a valódi modellel futó teszt külön
    `tests/integration/test_m4_paddle.py` fájlban található.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

from fct_engine.cli.main import build_parser
from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.hashing import hash_file
from fct_engine.ocr.paddle_engine import PaddleEngine

MODEL_FILES = ("inference.pdiparams", "inference.json", "inference.yml")
MODEL_DIRS = {"det": "PP-OCRv6_medium_det", "rec": "PP-OCRv6_medium_rec"}


def _create_models(root: Path) -> None:
    """Létrehozza mindkét modell mesterséges fájljait a tesztmappában."""
    for role, directory in MODEL_DIRS.items():
        model = root / directory
        model.mkdir(parents=True)
        for filename in MODEL_FILES:
            (model / filename).write_text(f"{role}:{filename}", encoding="utf-8")


def _model_hash(root: Path, role: str) -> str:
    """A három inference-állományból képzett Paddle szerep-lenyomat."""
    model = root / MODEL_DIRS[role]
    parts = [hash_file(model / filename).sha256 for filename in MODEL_FILES]
    return hashlib.sha256("+".join(parts).encode("ascii")).hexdigest()


def test_paddle_model_pin_covers_parameters_graph_and_config(tmp_path: Path) -> None:
    """A modellfájlok közül bármelyik változása érvényteleníti a rögzített hash-t."""
    _create_models(tmp_path)
    pins = {role: _model_hash(tmp_path, role) for role in MODEL_DIRS}
    PaddleEngine(sys.executable, tmp_path, pins)

    changed = tmp_path / MODEL_DIRS["det"] / "inference.yml"
    changed.write_text("megváltozott konfiguráció", encoding="utf-8")
    with pytest.raises(ProcessingError) as error:
        PaddleEngine(sys.executable, tmp_path, pins)
    assert error.value.code == "ocr_model_hash_mismatch"


def test_paddle_missing_inference_file_is_rejected(tmp_path: Path) -> None:
    """Hiányzó modellállomány esetén az adapter nem indul el csendes tartalékkal."""
    _create_models(tmp_path)
    (tmp_path / MODEL_DIRS["rec"] / "inference.yml").unlink()
    with pytest.raises(InputError) as error:
        PaddleEngine(sys.executable, tmp_path)
    assert error.value.code == "ocr_language_missing"


def test_process_cli_accepts_paddle_engine_override() -> None:
    """A `process` parancs megengedi a profil PaddleOCR-motorjának felülírását."""
    args = build_parser().parse_args(
        ["process", "--case-dir", "case", "--evidence-id", "evidence", "--ocr-engine",
         "paddleocr"])
    assert args.ocr_engine == "paddleocr"


def test_process_cli_uses_profile_engine_by_default() -> None:
    """A `--ocr-engine` hiánya nem írja felül a profilban megadott motort."""
    args = build_parser().parse_args(
        ["process", "--case-dir", "case", "--evidence-id", "evidence"])
    assert args.ocr_engine is None
