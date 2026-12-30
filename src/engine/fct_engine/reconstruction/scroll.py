"""A görgetés mértékének mérése két egymást követő képkocka képpontjaiból.

Cél:
    Valós felvételen a layout nem minden képkockán ugyanazokat a dobozokat
    találja meg (kimaradó fotó, lebegő dátumcímke, buborék nélküli emoji), ezért
    a dobozok egyezése önmagában nem igazolja a folytonosságot. A képpontok
    viszont igen: ha a nézetablak tartalma egy függőleges eltolással fedésbe
    hozható, az eltolás mértéke közvetlen geometriai bizonyíték.

Bemenet:
    Két azonos méretű, szürkeárnyalatos nézetablak-kivágás (előző, aktuális).

Kimenet:
    Az eltolás pixelben (``y_aktuális - y_előző``), vagy ``None``.

Korlátozások:
    Konzervatív: ``None``, ha nincs elég mintázat, ha az egyezés gyenge, vagy
    ha egy másik eltolás is közel olyan jól magyarázza a képet (ismétlődő
    tartalom). Ilyenkor a hívó a tartalmi illesztésre támaszkodik. A küszöbök
    egyetlen valós és a szintetikus felvételeken ellenőrzöttek.
"""

from __future__ import annotations

import cv2
import numpy as np
import numpy.typing as npt

#: Szürkeárnyalatos kép.
Gray = npt.NDArray[np.uint8]

#: A mérés kicsinyítése (a pontosság 2 eredeti pixel).
SCALE = 0.5
#: A jobb szélső sáv aránya, amely kimarad (görgetősáv, lebegő gomb).
RIGHT_MARGIN = 0.09
#: A mintasávok teteje és magassága a nézetablak arányában.
BAND_TOPS = (0.12, 0.3, 0.48, 0.66)
BAND_HEIGHT = 0.2
#: Ennél gyengébb sablonegyezés nem ad jelöltet.
MIN_PEAK = 0.7
#: A háttértől eltérő („tintás”) képpont küszöbe a mintasáv kiválasztásához,
#: és a tinta legkisebb aránya a sávban.
INK_DELTA = 18
MIN_INK = 0.01
#: Élpont: ennél nagyobb függőleges világosságugrás valamelyik képen.
EDGE_DELTA = 20
#: Két élpont egyezik, ha a világosságuk legfeljebb ennyiben tér el.
SAME_DELTA = 40
#: A legjobb jelölt legkisebb élegyezése és előnye a második előtt. Csak az
#: élpontok számítanak: az egyszínű buborék és a sima fotófelület elcsúsztatva
#: is „egyezik”, ezért nem különbözteti meg a jelölteket (valós felvétel).
MIN_AGREEMENT = 0.6
MIN_LEAD = 0.2
#: A közös rész legkisebb aránya és az élpontok legkisebb aránya benne.
MIN_OVERLAP = 0.3
MIN_EDGES = 0.002


def _peaks(response: npt.NDArray[np.float32], count: int, radius: int) -> list[int]:
    """A sablonválasz legfeljebb ``count`` elkülönülő csúcsa (sorindex)."""
    work = response.copy()
    found: list[int] = []
    for _ in range(count):
        index = int(np.argmax(work))
        if work[index] < MIN_PEAK:
            break
        found.append(index)
        work[max(0, index - radius):index + radius + 1] = -1.0
    return found


def _agreement(prev: Gray, cur: Gray, dy: int) -> float:
    """A közös részen az élpontok hányada, amely az eltolás után egyezik."""
    height = cur.shape[0]
    overlap = height - abs(dy)
    if overlap < MIN_OVERLAP * height:
        return 0.0
    a = prev[max(0, -dy):max(0, -dy) + overlap].astype(np.int16)
    b = cur[max(0, dy):max(0, dy) + overlap].astype(np.int16)
    edges = np.zeros(a.shape, bool)
    edges[1:] = (np.abs(np.diff(a, axis=0)) > EDGE_DELTA) \
        | (np.abs(np.diff(b, axis=0)) > EDGE_DELTA)
    total = int(edges.sum())
    if total < MIN_EDGES * edges.size:
        return 0.0
    return float((np.abs(a - b)[edges] <= SAME_DELTA).sum()) / total


def measure_scroll(prev: Gray, cur: Gray) -> int | None:
    """Az ``prev`` → ``cur`` görgetés mértéke eredeti pixelben (lásd a modul leírását).

    Args:
        prev: Az előző képkocka nézetablaka (szürke).
        cur: Az aktuális képkocka nézetablaka (szürke, azonos méret).

    Returns:
        ``y_cur - y_prev`` ugyanarra a tartalomra, vagy ``None``.
    """
    if prev.shape != cur.shape or min(prev.shape) < 100:
        return None
    width = int(prev.shape[1] * (1 - RIGHT_MARGIN))
    a = np.asarray(cv2.resize(prev[:, :width], None, fx=SCALE, fy=SCALE,
                              interpolation=cv2.INTER_AREA), np.uint8)
    b = np.asarray(cv2.resize(cur[:, :width], None, fx=SCALE, fy=SCALE,
                              interpolation=cv2.INTER_AREA), np.uint8)
    height = b.shape[0]
    band = int(height * BAND_HEIGHT)
    background = int(np.bincount(b.ravel(), minlength=256).argmax())
    candidates: set[int] = set()
    for top_frac in BAND_TOPS:
        top = int(height * top_frac)
        template = b[top:top + band]
        if float((np.abs(template.astype(np.int16) - background) > INK_DELTA).mean()) < MIN_INK:
            continue
        response = cv2.matchTemplate(a, template, cv2.TM_CCOEFF_NORMED)[:, 0]
        for y_prev in _peaks(np.nan_to_num(np.asarray(response, np.float32)), 4, 6):
            candidates.add(top - y_prev)
    if not candidates:
        return None
    # A csúcs egy pixellel elcsúszhat (élsimítás), ezért a szomszédokat is mérjük.
    scored = {dy: _agreement(a, b, dy)
              for c in candidates for dy in (c - 1, c, c + 1)}
    best = max(scored, key=lambda dy: (scored[dy], -abs(dy)))
    if scored[best] < MIN_AGREEMENT:
        return None
    runner_up = max((v for dy, v in scored.items() if abs(dy - best) > 3), default=0.0)
    if scored[best] - runner_up < MIN_LEAD:
        return None
    return round(best / SCALE)
