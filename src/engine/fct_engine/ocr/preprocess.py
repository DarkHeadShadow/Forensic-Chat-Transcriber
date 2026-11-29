"""OCR előtti, determinisztikus kép-előfeldolgozás.

Cél:
    A plan.md 6.4 és 14. szakasza: „eredeti crop változatlan; származtatott
    grayscale, kontraszt, nagyítás, küszöbölés külön”; az eredeti és az
    előfeldolgozott változatok külön mérendők.

Változatok:
    - ``original``: változatlan (összehasonlítási alap);
    - minden más változat előtt: piktogram (emoji) területek letakarása és
      jelölése (lásd :func:`find_pictographs`);
    - ``gray_norm``: szürkeárnyalat, polaritás-normalizálás (sötét szöveg
      világos alapon – pl. kék buborék fehér szövegénél invertálunk),
      fehér keret;
    - ``gray_norm_up2``: + 2× nagyítás (bikubikus);
    - ``clahe_up2``: + helyi kontrasztjavítás (CLAHE), 2× nagyítás;
    - ``otsu_up2``: + Otsu-binarizálás, 2× nagyítás.

Reprodukálhatóság:
    Minden változat tiszta függvénye az eredeti kivágásnak; a paraméterek és
    a származtatott kép PNG-lenyomata (SHA-256) az OCR-kísérlettel együtt
    rögzül, így a származtatott kép bármikor újra előállítható és
    ellenőrizhető (tárolni nem szükséges).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
import numpy as np
import numpy.typing as npt

from fct_engine.errors import InputError
from fct_engine.selection.metrics import BgrImage

#: A nem-eredeti változatok köré tett fehér keret (px). A Tesseract a kép
#: szélét érintő karaktereket gyakran elhagyja; a keret a tartalmat nem változtatja.
PAD_PX = 10

#: A CLAHE paraméterei (a szokásos, mérsékelt beállítás).
CLAHE_CLIP = 2.0
CLAHE_TILE = 8


@dataclass(frozen=True)
class Prepared:
    """Egy előfeldolgozott változat.

    Attributes:
        variant: A változat neve.
        image: Az OCR-nek átadott kép.
        scale: Nagyítási tényező (a szódobozok visszaszámításához).
        pad: Hozzáadott keret pixelben (nagyítás után).
        params: A lépések és paramétereik (auditba / adatbázisba).
        derived_sha256: A származtatott kép PNG-kódolásának lenyomata.
        pictographs: A letakart piktogram-gyanús területek (eredeti kivágás
            koordinátáiban); ezek nem átírható jelek, a review-ban jelölendők.
    """

    variant: str
    image: npt.NDArray[np.uint8]
    scale: float
    pad: int
    params: dict[str, object] = field(default_factory=dict)
    derived_sha256: str = ""
    pictographs: tuple[tuple[int, int, int, int], ...] = ()

    def to_crop(self, box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Egy, az előfeldolgozott képen mért dobozt az eredeti kivágás koordinátáiba vet."""
        x, y, w, h = box
        return (max(0, round((x - self.pad) / self.scale)),
                max(0, round((y - self.pad) / self.scale)),
                max(1, round(w / self.scale)), max(1, round(h / self.scale)))


#: Ennél kisebb (1–99. percentilis közti) világosság-terjedelemnél a képen
#: nincs érdemi kontraszt (pl. üres buborék): ilyenkor NEM nyújtunk, mert az
#: a zajt erősítené „szöveggé”.
MIN_STRETCH_RANGE = 40


def _gray_norm(image: BgrImage) -> tuple[npt.NDArray[np.uint8], bool]:
    """Szürkeárnyalat, polaritás-normalizálás és kontrasztnyújtás.

    - Polaritás: a háttér a többségi terület, ezért a medián világossága
      dönti el, kell-e invertálni (pl. kék buborék fehér szöveggel).
    - Nyújtás: a háttér 255-re, a szöveg 0 közelébe kerül, így a fehér keret
      a háttérrel azonos. (Nyújtás nélkül a 255-ös keret mesterséges élt adott
      a szürke háttér körül, és a Tesseract üres buborékra is „olvasott”
      szöveget – M4 mérés során talált hiba.)

    Returns:
        (kép, invertált-e).
    """
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gray = np.asarray(gray, np.uint8)
    inverted = float(np.median(gray)) < 128.0
    if inverted:
        gray = np.asarray(255 - gray, np.uint8)
    lo, hi = np.percentile(gray, [1, 99])
    if hi - lo >= MIN_STRETCH_RANGE:
        stretched = (gray.astype(np.float32) - lo) * (255.0 / (hi - lo))
        gray = np.asarray(np.clip(stretched, 0, 255), np.uint8)
    return np.asarray(gray, np.uint8), inverted


def _pad(gray: npt.NDArray[np.uint8]) -> npt.NDArray[np.uint8]:
    """Keret a kép mediánjával (= háttér) – így nem keletkezik mesterséges él."""
    value = int(np.median(gray))
    return np.asarray(cv2.copyMakeBorder(gray, PAD_PX, PAD_PX, PAD_PX, PAD_PX,
                                         cv2.BORDER_CONSTANT, value=value), np.uint8)


def _up2(gray: npt.NDArray[np.uint8]) -> npt.NDArray[np.uint8]:
    """2× bikubikus nagyítás."""
    return np.asarray(cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC),
                      np.uint8)


#: Piktogram-felismerés: minimális telítettség (HSV S, 0–255) és minimális
#: távolság a kitöltés–szöveg színszakasztól (az élsimítás keverékszínei
#: ezen a szakaszon vannak, így a betűk széle nem téves találat).
PICTO_MIN_SATURATION = 90
PICTO_MIN_SEGMENT_DIST = 50.0
#: A piktogram-befoglaló legalább ekkora hányada telített (sűrű) pixel. Mérés
#: (M4): emoji 0,65–0,72 (tömörített, kék buborékon kisebb is lehet); a színes,
#: félkövér feladónév betűi 0,34–0,6. A kettő sűrűséggel nem választható szét,
#: ezért a feladócímke-régióban nincs maszkolás (prepare: mask_pictographs);
#: a törzsszöveg Signalban színtelen, ott ez a küszöb elegendő.
PICTO_MIN_DENSITY = 0.45


def _segment_distance(pixels: npt.NDArray[np.float32], a: npt.NDArray[np.float32],
                      b: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
    """Pixelek (N×3) távolsága az ``a``–``b`` színszakasztól."""
    ab = b - a
    denom = float(np.dot(ab, ab)) or 1.0
    t = np.clip(((pixels - a) @ ab) / denom, 0.0, 1.0)
    closest = a + t[:, None] * ab
    return np.asarray(np.linalg.norm(pixels - closest, axis=1), np.float32)


def find_pictographs(image: BgrImage) -> list[tuple[int, int, int, int]]:
    """Emoji/piktogram-gyanús területek a kivágáson.

    Signalban az üzenetszöveg színtelen (fekete/fehér/szürke), az emoji
    telített és többszínű. Egy pixel piktogram-gyanús, ha telített ÉS messze
    van a kitöltőszín–szövegszín szakasztól. A kitöltőszín a leggyakoribb szín,
    a szövegszín a kitöltéstől legtávolabbi színtelen pixel. A szöveg nélküli,
    teljesen emoji buborék is felismerhető (ott nincs színtelen szöveg; a
    szakasz ekkor egy pontra zsugorodik).

    Args:
        image: BGR kivágás.

    Returns:
        A piktogramok befoglalói (x, y, szélesség, magasság), a kivágás koordinátáiban.
    """
    if image.ndim != 3 or image.size == 0:
        return []
    h, w = image.shape[:2]
    pixels = image.reshape(-1, 3).astype(np.float32)
    quant = (image.reshape(-1, 3) // 8).astype(np.int32)
    keys = quant[:, 0] * 1024 + quant[:, 1] * 32 + quant[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    fill = np.median(pixels[keys == values[int(np.argmax(counts))]], axis=0).astype(np.float32)
    sat = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[..., 1].reshape(-1)
    achromatic = sat < 40
    if achromatic.any():
        far = np.linalg.norm(pixels[achromatic] - fill, axis=1)
        text = pixels[achromatic][int(np.argmax(far))]
    else:
        text = fill
    candidate = (sat >= PICTO_MIN_SATURATION) & (
        _segment_distance(pixels, fill, text) >= PICTO_MIN_SEGMENT_DIST)
    raw_mask = candidate.reshape(h, w).astype(np.uint8)
    # Egy emoji többszínű foltokból áll: összevonjuk, majd az apró zajt elvetjük.
    size = max(3, h // 12)
    merged = cv2.morphologyEx(raw_mask, cv2.MORPH_CLOSE,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    n, _lab, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
    # Méretküszöb: egy emoji legalább akkora, mint egy nagybetű. A szöveg
    # betűmagasságát a színtelen, kitöltéstől távoli (= szöveg) pixelek
    # sorvetületéből becsüljük; szöveg nélkül (csak-emoji buborék) a kivágás
    # magasságából. A színaltömörítés okozta színes betűszegély ennél kisebb
    # és ritkás (M4 mérés: 8–15 px-es hamis találatok a 22 px-es betűk mellett).
    text_px = (achromatic & (np.linalg.norm(pixels - fill, axis=1) > 60)).reshape(h, w)
    bands = _row_bands(text_px.any(axis=1))
    glyph_h = float(np.median([e - s for s, e in bands])) if bands else h / 4.0
    min_side = max(4, round(0.8 * glyph_h))
    density = candidate.reshape(h, w)
    boxes = []
    for k in range(1, n):
        x, y, bw, bh, _area = (int(v) for v in stats[k])
        dense = float(density[y:y + bh, x:x + bw].mean()) >= PICTO_MIN_DENSITY
        if bw >= min_side and bh >= min_side and dense:
            boxes.append((x, y, bw, bh))
    return boxes


def _row_bands(rows: npt.NDArray[np.bool_]) -> list[tuple[int, int]]:
    """Egy logikai sorvetület összefüggő (≥ 3 px-es) szakaszai."""
    bands: list[tuple[int, int]] = []
    start: int | None = None
    for i, value in enumerate(rows):
        if value and start is None:
            start = i
        elif not value and start is not None:
            if i - start >= 3:
                bands.append((start, i))
            start = None
    if start is not None and len(rows) - start >= 3:
        bands.append((start, len(rows)))
    return bands


def _mask_pictographs(image: BgrImage) -> tuple[BgrImage, list[tuple[int, int, int, int]]]:
    """A piktogramokat a kitöltőszínnel letakarja (másolaton); a befoglalókat visszaadja."""
    boxes = find_pictographs(image)
    if not boxes:
        return image, []
    out = np.array(image, copy=True)
    border = np.concatenate([out[0], out[-1], out[:, 0], out[:, -1]])
    fill = tuple(int(v) for v in np.median(border, axis=0))
    for x, y, w, h in boxes:
        # A margó a piktogram méretével arányos: a tömörítés (JPEG) udvara
        # különben kilóg a takarásból, és nyújtás után „szövegnek” látszik.
        margin = max(2, round(0.2 * max(w, h)))
        cv2.rectangle(out, (max(0, x - margin), max(0, y - margin)),
                      (x + w + margin, y + h + margin), fill, -1)
    return out, boxes


def _original(image: BgrImage) -> Prepared:
    """Változatlan kép."""
    return Prepared("original", np.asarray(image, np.uint8), 1.0, 0, {"steps": []})


def _variant_gray_norm(image: BgrImage) -> Prepared:
    """Szürke, polaritás-normalizált, kerettel."""
    gray, inv = _gray_norm(image)
    return Prepared("gray_norm", _pad(gray), 1.0, PAD_PX,
                    {"steps": ["gray", "polarity", "pad"], "inverted": inv, "pad": PAD_PX})


def _variant_gray_norm_up2(image: BgrImage) -> Prepared:
    """Szürke, polaritás-normalizált, 2× nagyított, kerettel."""
    gray, inv = _gray_norm(image)
    return Prepared("gray_norm_up2", _pad(_up2(gray)), 2.0, PAD_PX,
                    {"steps": ["gray", "polarity", "upscale_cubic_2x", "pad"],
                     "inverted": inv, "pad": PAD_PX})


def _variant_clahe_up2(image: BgrImage) -> Prepared:
    """Szürke, polaritás, CLAHE, 2× nagyítás, keret."""
    gray, inv = _gray_norm(image)
    clahe = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=(CLAHE_TILE, CLAHE_TILE))
    out = np.asarray(clahe.apply(gray), np.uint8)
    return Prepared("clahe_up2", _pad(_up2(out)), 2.0, PAD_PX,
                    {"steps": ["gray", "polarity", "clahe", "upscale_cubic_2x", "pad"],
                     "inverted": inv, "clahe_clip": CLAHE_CLIP, "clahe_tile": CLAHE_TILE,
                     "pad": PAD_PX})


def _variant_otsu_up2(image: BgrImage) -> Prepared:
    """Szürke, polaritás, 2× nagyítás, Otsu-binarizálás, keret."""
    gray, inv = _gray_norm(image)
    _, binary = cv2.threshold(_up2(gray), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return Prepared("otsu_up2", _pad(np.asarray(binary, np.uint8)), 2.0, PAD_PX,
                    {"steps": ["gray", "polarity", "upscale_cubic_2x", "otsu", "pad"],
                     "inverted": inv, "pad": PAD_PX})


#: A változatok regisztere.
VARIANTS: dict[str, Callable[[BgrImage], Prepared]] = {
    "original": _original,
    "gray_norm": _variant_gray_norm,
    "gray_norm_up2": _variant_gray_norm_up2,
    "clahe_up2": _variant_clahe_up2,
    "otsu_up2": _variant_otsu_up2,
}


def prepare(image: BgrImage, variant: str, mask_pictographs: bool = True) -> Prepared:
    """Elkészít egy változatot, a származtatott kép lenyomatával.

    Args:
        image: Az eredeti kivágás (nem módosul).
        variant: A változat neve (:data:`VARIANTS`).
        mask_pictographs: A piktogramok letakarása (a nem-eredeti változatoknál).
            Színes szövegű régióban (Signal feladócímke) kikapcsolandó.

    Returns:
        Az előfeldolgozott változat.

    Raises:
        InputError: Ismeretlen változatnév.
    """
    builder = VARIANTS.get(variant)
    if builder is None:
        raise InputError("ocr_variant_unknown", "Ismeretlen előfeldolgozási változat.",
                         {"variant": variant, "known": sorted(VARIANTS)})
    # A nem-eredeti változatoknál az emoji/piktogram területeket letakarjuk:
    # nem átírható jelek, és különben a motor karaktereket „találna ki”
    # helyettük (M4 mérés: csak-emoji buborékra 6/6 kitalált szöveg).
    boxes: list[tuple[int, int, int, int]] = []
    source = image
    masking = variant != "original" and mask_pictographs
    if masking:
        source, boxes = _mask_pictographs(image)
    prepared = builder(source)
    params = dict(prepared.params)
    if masking:
        steps = params.get("steps", [])
        params["steps"] = ["mask_pictographs", *(steps if isinstance(steps, list) else [])]
        params["pictographs"] = [list(b) for b in boxes]
    ok, png = cv2.imencode(".png", prepared.image)
    digest = hashlib.sha256(np.asarray(png).tobytes()).hexdigest() if ok else ""
    return Prepared(prepared.variant, prepared.image, prepared.scale, prepared.pad,
                    params, digest, tuple(boxes))
