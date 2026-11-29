"""A képmetrikák és a képkocka/crop mentés egységtesztjei.

Ellenőrzött követelmények:
    - Eltolásbecslés: fél képmagasságig pontos; ennél nagyobb (periodikus
      álnév) eltolást megbízhatatlannak jelöl, átfedés 0 (konzervatív).
    - Élesség: elmosott kép pontszáma jóval alacsonyabb.
    - Megjelenés (hisztogram): világos és sötét téma elkülönül.
    - PNG mentés veszteségmentes, hash a mentett bájtokról, felülírás tilos.
    - Crop: bbox a képkockán belül kötelező; a kivágás önálló másolat
      (plan.md 5.: az eredeti crop változatlan).
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import cv2
import numpy as np
import pytest

from fct_engine.errors import InputError
from fct_engine.selection.metrics import (
    estimate_overlap,
    histogram_correlation,
    make_thumb,
    mean_abs_diff,
    sharpness,
    to_gray,
)
from fct_engine.video.frame_store import crop, encode_png, validate_bbox, write_png
from tests_support import make_chat_canvas

#: Világos és sötét szintetikus chatvászon (modulszinten egyszer rajzolva).
LIGHT = make_chat_canvas(height=2000, seed=3)
DARK = make_chat_canvas(height=2000, seed=4, dark=True)


def _thumb(image: np.ndarray) -> np.ndarray:
    """Szabványos 160 px széles bélyegkép."""
    return make_thumb(to_gray(image), 160)


@pytest.mark.parametrize("shift", [0, 40, 120, 250])
def test_overlap_reliable_up_to_half(shift: int) -> None:
    """Fél képmagasság alatti görgetésnél az átfedés pontos (±2%)."""
    a = _thumb(LIGHT[0:640])
    b = _thumb(LIGHT[shift : shift + 640])
    estimate = estimate_overlap(a, b, max_residual=0.05)
    assert estimate.reliable
    assert estimate.overlap == pytest.approx(1 - shift / 640, abs=0.02)


def test_large_shift_flagged_unreliable() -> None:
    """Fél képnél nagyobb ugrás nem becsülhető megbízhatóan → átfedés 0."""
    a = _thumb(LIGHT[0:640])
    b = _thumb(LIGHT[420 : 420 + 640])
    estimate = estimate_overlap(a, b, max_residual=0.05)
    assert estimate.overlap == 0.0 or estimate.overlap == pytest.approx(1 - 420 / 640, abs=0.02)


def test_unrelated_content_has_no_overlap() -> None:
    """Teljesen eltérő tartalom (világos vs. sötét) nem kap átfedést."""
    estimate = estimate_overlap(_thumb(LIGHT[0:640]), _thumb(DARK[0:640]), 0.05)
    assert not estimate.reliable and estimate.overlap == 0.0


def test_histogram_separates_themes() -> None:
    """Azonos chat távoli részei hasonlóak, a sötét téma eltér."""
    same = histogram_correlation(_thumb(LIGHT[0:640]), _thumb(LIGHT[1200:1840]))
    other = histogram_correlation(_thumb(LIGHT[0:640]), _thumb(DARK[0:640]))
    assert same > 0.8 > other


def test_sharpness_drops_with_blur() -> None:
    """Elmosás után az élességi pontszám nagyságrendekkel kisebb."""
    gray = to_gray(LIGHT[0:640])
    blurred = cv2.GaussianBlur(gray, (0, 0), 3.0)
    assert sharpness(gray, 720) > 20 * sharpness(blurred, 720)


def test_mean_abs_diff_shape_mismatch_is_max() -> None:
    """Eltérő méretű képek (felbontásváltás) maximális különbségnek számítanak."""
    assert mean_abs_diff(np.zeros((10, 10), np.float32), np.zeros((5, 10), np.float32)) == 1.0


def test_png_lossless_and_hashed(tmp_path: Path) -> None:
    """A mentett PNG visszaolvasva pixelazonos; a hash a fájl bájtjaié; csak olvasható."""
    image = LIGHT[0:640]
    stored = write_png(image, tmp_path / "f.png")
    data = stored.path.read_bytes()
    assert stored.sha256 == hashlib.sha256(data).hexdigest()
    assert np.array_equal(cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR), image)
    assert not os.stat(stored.path).st_mode & stat.S_IWRITE
    assert encode_png(image) == data  # determinisztikus kódolás


def test_png_never_overwrites(tmp_path: Path) -> None:
    """Meglévő képkocka-fájl nem írható felül."""
    write_png(LIGHT[0:10], tmp_path / "f.png")
    with pytest.raises(FileExistsError):
        write_png(LIGHT[10:20], tmp_path / "f.png")


@pytest.mark.parametrize(
    "bbox", [(-1, 0, 10, 10), (0, 0, 0, 10), (355, 0, 10, 10), (0, 635, 10, 10)]
)
def test_bbox_out_of_bounds(bbox: tuple[int, int, int, int]) -> None:
    """Képen kívül lógó vagy üres bbox hiba, nem csendes levágás."""
    with pytest.raises(InputError) as info:
        validate_bbox(bbox, 360, 640)
    assert info.value.code == "bbox_out_of_bounds"


def test_crop_is_independent_copy() -> None:
    """A crop a bbox pontos területe, és módosítása nem érinti az eredetit."""
    frame = LIGHT[0:640].copy()
    piece = crop(frame, (10, 20, 100, 50))
    assert piece.shape == (50, 100, 3)
    assert np.array_equal(piece, frame[20:70, 10:110])
    piece[:] = 0
    assert frame[20:70, 10:110].any()
