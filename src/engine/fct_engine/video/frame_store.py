"""Képkockák és kivágások (crop) veszteségmentes mentése és hash-elése.

Cél:
    A plan.md 5. szakasza: a kiválasztott képkocka pontos PNG-je mindig
    elérhető legyen, SHA-256-tal; a kivágás az eredeti, orientált képkocka
    pixelkoordinátáiban megadott bbox alapján készüljön, és saját hash-t
    kapjon (M3-tól a layout ezt használja).

Felelősség:
    - PNG kódolás (veszteségmentes) és lenyomat a *mentett bájtokról*.
    - Kizárólagos létrehozás (meglévő fájlt nem írunk felül), fsync,
      csak olvasható attribútum.
    - Bbox érvényesítés: negatív, nulla méretű vagy képen kívül lógó
      téglalap hiba, nem csendes levágás – a forrásmegjelölés pontossága
      fontosabb, mint hogy „valami” crop elkészüljön.

Korlátozások:
    Az eredeti képkocka/crop sosem módosul; előfeldolgozott változatok
    (kontraszt, nagyítás) külön fájlok lesznek (M4).
"""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from fct_engine.errors import InputError, IntegrityError, ProcessingError
from fct_engine.selection.metrics import BgrImage

#: PNG tömörítési szint (0–9). A 3 gyors, és a kimenet veszteségmentes;
#: a szint csak a fájlméretet befolyásolja, a pixeleket nem.
PNG_COMPRESSION = 3


@dataclass(frozen=True)
class StoredImage:
    """Egy mentett kép adatai.

    Attributes:
        path: A fájl útvonala.
        sha256: A mentett PNG bájtok SHA-256 lenyomata.
        width: Szélesség pixelben.
        height: Magasság pixelben.
    """

    path: Path
    sha256: str
    width: int
    height: int


def encode_png(image: BgrImage) -> bytes:
    """Veszteségmentes PNG-be kódolja a képet.

    Args:
        image: BGR (vagy szürke) uint8 kép.

    Returns:
        A PNG fájl bájtjai.

    Raises:
        ProcessingError: Ha az OpenCV nem tudja kódolni a képet.
    """
    ok, buffer = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, PNG_COMPRESSION])
    if not ok:
        raise ProcessingError("png_encode_failed", "A PNG kódolás sikertelen.")
    return bytes(np.asarray(buffer).tobytes())


def write_png(image: BgrImage, path: Path) -> StoredImage:
    """PNG-ként menti a képet kizárólagos létrehozással, csak olvashatóvá téve.

    Args:
        image: A mentendő kép.
        path: A még nem létező célfájl.

    Returns:
        A mentett kép adatai (a hash a lemezre írt bájtokról).
    """
    data = encode_png(image)
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path, stat.S_IREAD)
    return StoredImage(
        path=path,
        sha256=hashlib.sha256(data).hexdigest(),
        width=int(image.shape[1]),
        height=int(image.shape[0]),
    )


def validate_bbox(bbox: tuple[int, int, int, int], width: int, height: int) -> None:
    """Ellenőrzi, hogy a ``[x, y, width, height]`` bbox teljesen a képen belül van.

    Args:
        bbox: Bal felső sarok és méret, orientált képkocka-pixelben.
        width: A képkocka szélessége.
        height: A képkocka magassága.

    Raises:
        InputError: Érvénytelen vagy képen kívül lógó bbox esetén.
    """
    x, y, w, h = bbox
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > width or y + h > height:
        raise InputError(
            "bbox_out_of_bounds",
            "A kivágási téglalap érvénytelen vagy kilóg a képkockából.",
            {"bbox": list(bbox), "frame_size": [width, height]},
        )


def crop(image: BgrImage, bbox: tuple[int, int, int, int]) -> BgrImage:
    """Kivágja a bbox területét (másolatként, az eredetit nem érintve).

    Args:
        image: Az orientált képkocka.
        bbox: ``[x, y, width, height]`` pixelben.

    Returns:
        A kivágott kép önálló másolata.
    """
    validate_bbox(bbox, int(image.shape[1]), int(image.shape[0]))
    x, y, w, h = bbox
    return np.ascontiguousarray(image[y : y + h, x : x + w]).copy()


def read_verified_png(path: Path, expected_sha256: str, frame_id: str) -> np.ndarray:
    """Beolvas egy képkocka-PNG-t, előtte a hash-ét ellenőrizve.

    Raises:
        IntegrityError: Hiányzó vagy módosult képkocka-fájl.
    """
    if not path.is_file():
        raise IntegrityError("frame_png_missing", "Hiányzó képkocka-fájl.", {"frame_id": frame_id})
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise IntegrityError("frame_png_tampered", "A képkocka-fájl hash-e eltér.",
                             {"frame_id": frame_id})
    # Bájtokból dekódolunk: a cv2.imread Windowson nem kezeli az ékezetes útvonalat.
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise IntegrityError("frame_png_unreadable", "A képkocka-fájl nem dekódolható.",
                             {"frame_id": frame_id})
    return np.asarray(image)
