"""Olcsó képmetrikák a képkocka-kiválasztáshoz.

Cél:
    Minden dekódolt képkocka gyors előszűrése (plan.md 6.2): kicsinyített
    szürkeárnyalatos bélyegkép, élesség (Laplace-variancia), átlagos
    különbség és függőleges/vízszintes eltolás (fázis-korreláció) becslése.

Felelősség:
    Tiszta függvények, mellékhatás nélkül; a döntést a ``selector`` hozza.

Korlátozások:
    - A különbségek 0–1 skálára normalizáltak (0 = azonos, 1 = maximális).
    - A fázis-korreláció periodikus: fél képnél nagyobb eltolást rövidebbnek
      láthat. Ezért az eltolást mindig ellenőrizzük az illesztett képek
      maradék különbségével; rossz becslés esetén az átfedés 0 (konzervatív:
      inkább jelzünk hiányt, mint hogy elhallgassuk).
    - A színt nem használjuk (plan.md 6.3: a szín önmagában nem elég).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
import numpy.typing as npt

#: Szürkeárnyalatos, 0–255 értékű float32 bélyegkép.
Thumb = npt.NDArray[np.float32]

#: BGR, uint8 kép (OpenCV konvenció).
BgrImage = npt.NDArray[np.uint8]


def to_gray(image: BgrImage) -> npt.NDArray[np.uint8]:
    """BGR képből szürkeárnyalatos képet készít.

    Args:
        image: H×W×3 BGR kép.

    Returns:
        H×W uint8 szürkeárnyalatos kép.
    """
    return np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), dtype=np.uint8)


def resize_to_width(gray: npt.NDArray[np.uint8], width: int) -> npt.NDArray[np.uint8]:
    """Arányosan kicsinyít a megadott szélességre (nagyítás nélkül).

    Args:
        gray: Szürkeárnyalatos kép.
        width: Célszélesség pixelben.

    Returns:
        A kicsinyített kép; ha már keskenyebb, változatlanul.
    """
    h, w = gray.shape[:2]
    if w <= width:
        return gray
    new_h = max(1, round(h * width / w))
    # INTER_AREA: kicsinyítésnél ez adja a legkevesebb álkontúrt (aliasing).
    return np.asarray(cv2.resize(gray, (width, new_h), interpolation=cv2.INTER_AREA))


def make_thumb(gray: npt.NDArray[np.uint8], width: int) -> Thumb:
    """Összehasonlító bélyegképet készít.

    Args:
        gray: Szürkeárnyalatos teljes kép.
        width: Bélyegkép-szélesség.

    Returns:
        Float32 bélyegkép (0–255).
    """
    return resize_to_width(gray, width).astype(np.float32)


def sharpness(gray: npt.NDArray[np.uint8], width: int) -> float:
    """Élességi pontszám: a Laplace-szűrt kép varianciája.

    A képet előbb egységes szélességre kicsinyítjük, hogy a pontszám
    (és így a profil küszöbe) ne függjön a felvétel felbontásától.

    Args:
        gray: Szürkeárnyalatos kép.
        width: Mérési szélesség.

    Returns:
        Nemnegatív szám; nagyobb = élesebb. Egyszínű képre 0.
    """
    small = resize_to_width(gray, width)
    return float(cv2.Laplacian(small, cv2.CV_64F).var())


def mean_abs_diff(a: Thumb, b: Thumb) -> float:
    """Két azonos méretű bélyegkép átlagos abszolút különbsége, 0–1 skálán.

    Args:
        a: Első bélyegkép.
        b: Második bélyegkép.

    Returns:
        0 (azonos) és 1 (teljesen ellentétes) közötti érték. Eltérő méretnél
        (pl. felbontásváltás a felvételben) 1 – ez maximális változásnak számít.
    """
    if a.shape != b.shape:
        return 1.0
    return float(np.mean(np.abs(a - b)) / 255.0)


def local_max_diff(a: Thumb, b: Thumb, cell: int = 8) -> float:
    """A legnagyobb cellánkénti átlagos különbség (0–1).

    A teljes képre átlagolt különbség vak az apró, helyi változásokra (egy
    reakció-emoji vagy időbélyeg a képterület töredéke); ez a mérték a
    bélyegképet ``cell × cell`` pixeles cellákra bontja, és a legjobban
    megváltozott cella átlagát adja. Így egy kis, de valódi változás is
    kimutatható, miközben az egyenletes tömörítési zaj kiátlagolódik.

    Args:
        a: Első bélyegkép.
        b: Második bélyegkép.
        cell: Cellaméret bélyegkép-pixelben.

    Returns:
        0 és 1 közötti érték; eltérő méretnél 1.
    """
    if a.shape != b.shape:
        return 1.0
    diff = np.abs(a - b)
    h, w = diff.shape
    rows, cols = max(1, h // cell), max(1, w // cell)
    # INTER_AREA kicsinyítés = cellánkénti átlag (a maradék szélsávot is beleszámítja).
    blocks = cv2.resize(diff, (cols, rows), interpolation=cv2.INTER_AREA)
    return float(np.max(blocks) / 255.0)


def histogram_correlation(a: Thumb, b: Thumb, bins: int = 32) -> float:
    """Két bélyegkép világosság-hisztogramjának korrelációja (−1 … 1).

    A térbeli elrendezéstől független „megjelenés” mérték: ugyanazon chat
    felület két, egymástól távoli részlete (gyors görgetés) hasonló
    hisztogramú, míg egy másik alkalmazás / téma (valódi vágás) jellemzően
    eltérő.

    Args:
        a: Első bélyegkép.
        b: Második bélyegkép.
        bins: A hisztogram rekeszeinek száma.

    Returns:
        A Pearson-korreláció; 1 = azonos eloszlás.
    """
    hist_a = cv2.calcHist([a], [0], None, [bins], [0.0, 256.0])
    hist_b = cv2.calcHist([b], [0], None, [bins], [0.0, 256.0])
    return float(cv2.compareHist(hist_a, hist_b, cv2.HISTCMP_CORREL))


@dataclass(frozen=True)
class OverlapEstimate:
    """Két bélyegkép közötti eltolás- és átfedésbecslés.

    Attributes:
        dx: Becsült vízszintes eltolás bélyegkép-pixelben.
        dy: Becsült függőleges eltolás bélyegkép-pixelben.
        overlap: A közös tartalom becsült aránya (0–1); megbízhatatlan
            becslésnél 0.
        residual: Az illesztett közös rész átlagos különbsége (0–1).
        reliable: Igaz, ha az eltolással illesztett képek valóban egyeznek.
    """

    dx: float
    dy: float
    overlap: float
    residual: float
    reliable: bool


def background_level(*thumbs: Thumb) -> float:
    """A bélyegképek EGYÜTTES leggyakoribb (háttér-) szürkeértéke."""
    joined = np.concatenate([np.round(t).astype(np.int32).ravel() for t in thumbs])
    values, counts = np.unique(joined, return_counts=True)
    return float(values[int(np.argmax(counts))])


def flatten_background(thumb: Thumb, delta: float, level: float | None = None) -> Thumb:
    """A háttérhez (leggyakoribb értékhez) ``delta``-nál közelebbi pixelek kisimítása.

    Args:
        thumb: Bélyegkép.
        delta: Szürkeárnyalat-különbség (0–255).
        level: A háttérérték; ``None`` esetén a bélyegkép saját leggyakoribb
            értéke. Két kép összevetésénél KÖZÖS érték kell: ha az egyik
            képkockán a buborékszín a leggyakoribb, eltérő kisimítás hamis
            maradékot adna (M9 benchmark).

    Returns:
        Új bélyegkép, amelyben a háttérközeli pixelek a háttérértéket kapják.
    """
    mode = background_level(thumb) if level is None else level
    return np.asarray(np.where(np.abs(thumb - mode) < delta, mode, thumb), np.float32)


def estimate_overlap(a: Thumb, b: Thumb, max_residual: float,
                     flatten_delta: float = 0.0) -> OverlapEstimate:
    """Megbecsüli, mennyire fedi egymást két bélyegkép (görgetés modell).

    Lépések:
        1. Fázis-korrelációval eltolást becslünk (Hanning-ablakkal, hogy a
           képszélek ne torzítsák).
        2. A becsült eltolással kivágjuk mindkét kép közös részét, és
           megmérjük a maradék különbséget.
        3. Ha a maradék kicsi, az eltolás hiteles, és az átfedés a közös
           terület aránya; különben átfedés = 0.

    Args:
        a: A korábbi (pl. utoljára kiválasztott) bélyegkép.
        b: Az aktuális bélyegkép.
        max_residual: A hitelesnek elfogadott legnagyobb maradék különbség.
        flatten_delta: Ha pozitív, mindkét bélyegkép háttérközeli pixeleit
            kisimítjuk a becslés előtt (statikus, halvány mintázatú háttérhez –
            lásd ``SelectionConfig.motion_flatten_delta``).

    Returns:
        Az átfedésbecslés.
    """
    if a.shape != b.shape:
        return OverlapEstimate(0.0, 0.0, 0.0, 1.0, False)
    if flatten_delta > 0:
        level = background_level(a, b)
        a = flatten_background(a, flatten_delta, level)
        b = flatten_background(b, flatten_delta, level)
    h, w = a.shape
    window = cv2.createHanningWindow((w, h), cv2.CV_32F)
    (dx, dy), _response = cv2.phaseCorrelate(a, b, window)
    ix, iy = round(dx), round(dy)
    if abs(ix) >= w or abs(iy) >= h:
        return OverlapEstimate(dx, dy, 0.0, 1.0, False)
    # A phaseCorrelate konvenciója: b(x, y) ≈ a(x - dx, y - dy). A közös rész
    # a-ban [max(0,-d), N-max(0,d)), b-ben [max(0,d), N-max(0,-d)).
    a_part = a[max(0, -iy): h - max(0, iy), max(0, -ix): w - max(0, ix)]
    b_part = b[max(0, iy): h - max(0, -iy), max(0, ix): w - max(0, -ix)]
    if a_part.size == 0:
        return OverlapEstimate(dx, dy, 0.0, 1.0, False)
    residual = float(np.mean(np.abs(a_part - b_part)) / 255.0)
    reliable = residual <= max_residual
    overlap = (1.0 - abs(iy) / h) * (1.0 - abs(ix) / w) if reliable else 0.0
    return OverlapEstimate(dx, dy, overlap, residual, reliable)
