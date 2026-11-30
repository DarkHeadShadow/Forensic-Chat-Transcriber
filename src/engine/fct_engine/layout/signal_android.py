"""Signal Android layout-adapter (világos és sötét téma, álló kép).

Cél:
    A plan.md 6.3 és 9. szakasza (M3): fejléc, nézetablak, beviteli sáv,
    dátumelválasztó, buborék, lábléc (idő), feladócímke, idézet, csatolmány,
    reakció és avatar régiók felismerése; csonkolt buborékok jelölése;
    ismeretlen felületen ``unsupported`` állapot, hamis buborékok nélkül.

Módszer (geometria elsődleges, szín kiegészítő – plan.md 6.3):
    1. Háttérszín: a középső sávok leggyakoribb (kvantált) színe; téma a
       világosságából.
    2. Nem-háttér maszk → rövid zárás (szövegvonások összeforrasztása) →
       nyitás (vékony szöveg és ikonok eltávolítása) = „kitöltött felületek”.
    3. Fejléc / beviteli sáv: a kép tetején/alján lévő tartalomblokk sorvetülete.
    4. Buborék-jelöltek: a nézetablakba eső kitöltött komponensek, minimális
       méret és kitöltöttség (lekerekített téglalap ≈ 0,9) alapján; az irányt a
       bal/jobb margóhoz igazodás adja (a szín nem dönt).
    5. Alrégiók a buborékon belül: kitöltőszíntől eltérő, egybefüggő terület →
       idézet (egyszínű) vagy csatolmány (sokszínű); szövegsorok a kitöltéssel
       kontrasztos pixelek sorvetületéből; lábléc = kisebb utolsó sor jobb
       oldali csoportja; feladócímke = eltérő színű első sor (bejövőnél).
    6. Állapot: kevés háttér (pl. tapéta, fénykép, színsáv), nincs buborék vagy
       sok bizonytalan irány → ``unsupported``.

Egységek:
    A küszöbök dp-ben értendők; ``d = képszélesség / 360`` px/dp (álló,
    teljes képernyős felvétel). A betűméret-beállítás a szöveget méretezi, a
    dp-alapú geometriát (margók, sarkok) nem.

Korlátozások (dokumentált, M8-ban valós felvételeken mérendő):
    - Egyedi háttérkép (tapéta) és színátmenetes buborék nem támogatott.
    - Fekvő tájolás, kijelzőfotó (perspektíva) nem támogatott.
    - A modell szintetikus, nyilvános képernyőképek alapján közelített
      felületen kalibrált; a valódi Signal felületen mért pontosság eltérhet.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, fields

import cv2
import numpy as np
import numpy.typing as npt

from fct_engine.errors import InputError
from fct_engine.layout.model import Box, BubbleRegion, Direction, FrameLayout, Theme
from fct_engine.selection.metrics import BgrImage

#: Az adapter algoritmusának verziója (az observation rekordokba kerül).
ADAPTER_VERSION = "0.3.0"

#: Logikai maszk / címketömb típusok.
Mask = npt.NDArray[np.bool_]

#: dp → pixel átváltó (a képszélességből számolt sűrűséggel).
Px = Callable[[float], int]


@dataclass(frozen=True)
class SignalLayoutConfig:
    """A Signal adapter küszöbei (dp vagy arány; lásd profiles/signal/README.md)."""

    bg_delta: int = 14
    min_bg_fraction: float = 0.9
    inner_margin_dp: float = 2.0
    ring_dp: float = 3.0
    open_dp: float = 9.0
    header_min_dp: float = 40.0
    header_search_frac: float = 0.15
    header_gap_dp: float = 8.0
    composer_search_frac: float = 0.15
    composer_gap_dp: float = 12.0
    min_bubble_h_dp: float = 30.0
    min_bubble_w_dp: float = 40.0
    min_partial_h_dp: float = 6.0
    min_fill_ratio: float = 0.8
    min_partial_fill_ratio: float = 0.6
    edge_margin_max_dp: float = 20.0
    avatar_edge_margin_max_dp: float = 64.0
    min_opposite_gap_dp: float = 40.0
    partial_edge_tol_dp: float = 3.0
    straight_edge_min: float = 0.9
    region_delta: int = 18
    region_open_dp: float = 6.0
    region_min_h_dp: float = 18.0
    region_min_w_frac: float = 0.35
    quote_uniform_min: float = 0.55
    text_delta: int = 45
    line_merge_gap_dp: float = 1.5
    footer_right_dp: float = 28.0
    footer_min_left_frac: float = 0.3
    footer_cluster_gap_dp: float = 6.0
    #: Keskeny buborékban a lábléc-sor magasságának felső korlátja a
    #: legmagasabb törzssorhoz képest (a lábléc betűmérete kisebb).
    footer_small_frac: float = 0.9
    sender_color_delta: float = 60.0
    reaction_max_h_dp: float = 34.0
    reaction_max_w_dp: float = 90.0
    reaction_attach_dp: float = 14.0
    reaction_delta: int = 9
    reaction_search_dp: float = 24.0
    avatar_max_dp: float = 44.0
    date_center_tol_frac: float = 0.1
    date_max_h_dp: float = 30.0
    #: A dátumelválasztó legkisebb szélessége (a „Ma” is szélesebb ennél).
    date_min_w_dp: float = 14.0
    #: Egy dátumsor szavai közti legnagyobb köz (az összevonáshoz).
    date_word_gap_dp: float = 24.0
    max_unknown_fraction: float = 0.2

    def __post_init__(self) -> None:
        """Alapvető tartomány-ellenőrzés.

        Raises:
            InputError: Negatív méret vagy 0–1 tartományon kívüli arány esetén.
        """
        bad = [f.name for f in fields(self) if float(getattr(self, f.name)) < 0]
        for name in ("min_bg_fraction", "min_fill_ratio", "min_partial_fill_ratio",
                     "region_min_w_frac",
                     "quote_uniform_min", "footer_min_left_frac", "footer_small_frac",
                     "date_center_tol_frac",
                     "max_unknown_fraction", "header_search_frac", "composer_search_frac"):
            if not 0.0 <= float(getattr(self, name)) <= 1.0:
                bad.append(name)
        if bad:
            raise InputError("layout_config_invalid", "Érvénytelen layout-konfiguráció.",
                             {"fields": sorted(set(bad))})

    def to_dict(self) -> dict[str, object]:
        """Szótár (audit és konfiguráció-hash számára)."""
        return asdict(self)


def layout_config_from_mapping(data: object) -> SignalLayoutConfig:
    """Profil ``layout`` szakaszából konfigurációt készít (szigorú kulcsellenőrzéssel).

    Raises:
        InputError: Nem objektum, ismeretlen kulcs, nem szám érték.
    """
    if not isinstance(data, dict):
        raise InputError("layout_config_invalid", "A layout szakasz nem objektum.")
    known = {f.name: f for f in fields(SignalLayoutConfig)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise InputError("layout_config_unknown_key", "Ismeretlen layout-kulcs.",
                         {"keys": unknown})
    values: dict[str, int | float] = {}
    for key, raw in data.items():
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise InputError("layout_config_type", "Nem szám érték.", {"key": key})
        if known[key].type == "int" and not isinstance(raw, int):
            raise InputError("layout_config_type", "Egész szám szükséges.", {"key": key})
        values[key] = raw
    return SignalLayoutConfig(**values)  # type: ignore[arg-type]


# =============================================================================
# Segédfüggvények
# =============================================================================


def _kernel(px: int) -> npt.NDArray[np.uint8]:
    """Ellipszis alakú morfológiai elem (legalább 1 px)."""
    size = max(1, int(px))
    return np.asarray(cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)), np.uint8)


def estimate_background(image: BgrImage, edge_px: int | None = None) -> tuple[int, int, int]:
    """A háttérszín becslése a kép két szélső függőleges sávjából.

    A buborékoknak mindig van oldalmargója, ezért a bal és jobb szélső sáv
    (``edge_px``) a beszélgetés-területen gyakorlatilag csak hátteret tartalmaz.
    A teljes képre számolt leggyakoribb szín ehhez képest megbízhatatlan:
    nagy betűméretnél a kimenő buborékok több területet foglalhatnak, mint
    a háttér (M3 mérés során talált hiba). A felső és alsó 20% (fejléc,
    beviteli sáv) kimarad.

    Args:
        image: BGR kép.
        edge_px: A szélső sávok szélessége; ``None`` esetén a szélesség 1%-a.

    Returns:
        BGR háttérszín.
    """
    h, w = image.shape[:2]
    edge = max(2, edge_px if edge_px is not None else w // 100)
    rows = image[int(h * 0.2): int(h * 0.8)]
    band = np.concatenate([rows[:, :edge].reshape(-1, 3), rows[:, w - edge:].reshape(-1, 3)])
    return _mode_color(band)


def _mode_color(pixels: npt.NDArray[np.uint8]) -> tuple[int, int, int]:
    """Pixellista leggyakoribb (8-as kvantálású) színe, a rekesz mediánjaként.

    Args:
        pixels: N×3 BGR pixelek.

    Returns:
        BGR szín.
    """
    flat = pixels.reshape(-1, 3)
    quant = (flat // 8).astype(np.int32)
    keys = quant[:, 0] * 1024 + quant[:, 1] * 32 + quant[:, 2]
    values, counts = np.unique(keys, return_counts=True)
    members = flat[keys == values[int(np.argmax(counts))]]
    med = np.median(members, axis=0)
    return int(med[0]), int(med[1]), int(med[2])


def _row_extent(row: Mask) -> float:
    """Egy maszksor kitöltött kiterjedése (első és utolsó igaz pixel távolsága) / szélesség.

    A kitöltöttség helyett a kiterjedést mérjük: a levágott élbe belógó,
    háttérszínű betűvonások lyukakat okoznak, de a kiterjedést nem csökkentik;
    a lekerekített sarok viszont igen.
    """
    xs = np.flatnonzero(row)
    if xs.size == 0:
        return 0.0
    return float(xs[-1] - xs[0] + 1) / float(row.size)


def _erode(mask: Mask, size: int) -> Mask:
    """Erózió, amely a kivágás szélén KÍVÜL hátteret feltételez.

    Az OpenCV alapértelmezésben a képen kívüli területet kitöltöttnek veszi,
    így a kivágás szélén nem erodálna – a buborék szélső oszlopa hamis
    „szövegsávként” maradna meg (M3 mérés során talált hiba).

    Args:
        mask: Logikai maszk.
        size: A (kör alakú) szerkesztőelem átmérője pixelben.

    Returns:
        Az erodált logikai maszk.
    """
    eroded = cv2.erode(mask.astype(np.uint8), _kernel(size), borderType=cv2.BORDER_CONSTANT,
                       borderValue=0)
    return np.asarray(eroded > 0)


def _fill_holes(mask: Mask) -> npt.NDArray[np.uint8]:
    """Kitölti a maszk körülzárt lyukait (külső kontúrok kitöltésével).

    Args:
        mask: Logikai maszk.

    Returns:
        0/1 uint8 maszk, lyukak nélkül.
    """
    out = np.zeros(mask.shape, np.uint8)
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(out, contours, -1, 1, thickness=cv2.FILLED)
    return out


def _theme(bg: tuple[int, int, int]) -> Theme:
    """Téma a háttér világosságából (ITU-R BT.601 súlyokkal)."""
    luma = 0.114 * bg[0] + 0.587 * bg[1] + 0.299 * bg[2]
    if luma >= 180:
        return "light"
    if luma <= 80:
        return "dark"
    return "unknown"


def _color_diff(image: BgrImage, color: tuple[int, int, int]) -> npt.NDArray[np.int16]:
    """Csatornánkénti legnagyobb abszolút eltérés egy referenciaszíntől."""
    ref = np.array(color, dtype=np.int16)
    return np.asarray(np.max(np.abs(image.astype(np.int16) - ref), axis=2), np.int16)


def _bands(profile: npt.NDArray[np.bool_], merge_gap: int) -> list[tuple[int, int]]:
    """Egy logikai vetület összefüggő szakaszai ``(kezdet, vég_kizárólagos)``.

    A ``merge_gap``-nél nem hosszabb hézagok összevonódnak.
    """
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i, value in enumerate(profile):
        if value and start is None:
            start = i
        elif not value and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(profile)))
    merged: list[tuple[int, int]] = []
    for run in runs:
        if merged and run[0] - merged[-1][1] <= merge_gap:
            merged[-1] = (merged[-1][0], run[1])
        else:
            merged.append(run)
    return merged


def _bbox_of(mask: Mask, ox: int = 0, oy: int = 0) -> Box | None:
    """A maszk igaz pixeleinek befoglalója (eltolással), vagy ``None``."""
    ys, xs = np.nonzero(mask)
    if ys.size == 0:
        return None
    return (int(xs.min()) + ox, int(ys.min()) + oy, int(xs.max() - xs.min() + 1),
            int(ys.max() - ys.min() + 1))


def _left_half_height(band: Mask, x0: int, width: int) -> float:
    """Egy szövegsor bal felének tintamagassága (px).

    Args:
        band: A sor sávja a buborék szövegmaszkjából (buborék-relatív oszlopok).
        x0: A sor bal széle a buborékon belül.
        width: A sor szélessége.

    Returns:
        A bal fél oszlopaiban levő szövegpixelek függőleges kiterjedése;
        ha ott nincs szövegpixel, végtelen (így a hívó próbája nem teljesül).
    """
    half = band[:, x0:x0 + max(width // 2, 1)]
    bbox = _bbox_of(half)
    return float(bbox[3]) if bbox is not None else float("inf")


# =============================================================================
# Adapter
# =============================================================================


class SignalAndroidAdapter:
    """Signal Android chatképernyő layout-felismerője (lásd a modul leírását)."""

    name = "signal-android"
    version = ADAPTER_VERSION

    def __init__(self, config: SignalLayoutConfig | None = None) -> None:
        """Létrehozza az adaptert.

        Args:
            config: Küszöbök; ``None`` esetén az alapértékek.
        """
        self.config = config or SignalLayoutConfig()

    # --- fő belépési pont -----------------------------------------------------

    def analyze(self, image: BgrImage) -> FrameLayout:
        """Elemzi az orientált képkockát (lásd :class:`LayoutAdapter`)."""
        cfg = self.config
        h, w = image.shape[:2]
        d = w / 360.0
        def dp(value: float) -> int:
            """Dp → px átváltás (legalább 1 px)."""
            return int(max(1, round(value * d)))

        warnings: list[str] = []
        if h < w:
            # Fekvő tájolás: a profil csak álló képet támogat (plan.md 2.).
            return FrameLayout(self.name, self.version, "unsupported", "unknown",
                               (0, 0, w, h), warnings=("landscape_not_supported",))

        bg = estimate_background(image, dp(4))
        theme = _theme(bg)
        diff_bg = _color_diff(image, bg)
        nonbg: Mask = diff_bg > cfg.bg_delta

        header_bottom = self._find_header(nonbg, dp)
        composer_top = self._find_composer(nonbg, dp)
        if header_bottom == 0:
            warnings.append("header_not_found")
        if composer_top == h:
            warnings.append("composer_not_found")
        viewport: Box = (0, header_bottom, w, composer_top - header_bottom)
        header = (0, 0, w, header_bottom) if header_bottom > 0 else None
        composer = (0, composer_top, w, h - composer_top) if composer_top < h else None

        # Egyszínű háttér-próba a szélső margósávokon: Signalban a buborékok
        # mellett a háttér mindig egyszínű; tapéta, fénykép vagy színsáv esetén
        # nem. (A teljes nézetablak háttéraránya rossz jel: sűrű, nagybetűs
        # beszélgetésben a buborékok a terület többségét fedik – M3 mérés.)
        edge = dp(4)
        strips = np.concatenate([nonbg[header_bottom:composer_top, :edge].ravel(),
                                 nonbg[header_bottom:composer_top, w - edge:].ravel()])
        bg_fraction = 1.0 - float(strips.mean()) if strips.size else 0.0
        if theme == "unknown":
            warnings.append("theme_unknown")
        if bg_fraction < cfg.min_bg_fraction:
            warnings.append("background_not_uniform")
            return FrameLayout(self.name, self.version, "unsupported", theme, viewport,
                               header, composer, warnings=tuple(warnings))

        # Kitöltött felületek: kontúr-alapú lyukkitöltés (a buborékban lévő,
        # háttérszínű betűk lyukait zárja be, de külső rést – pl. a reakció
        # háttérszínű körvonalát – NEM hidal át, szemben a morfológiai zárással),
        # majd nyitás (vékony szöveg és ikonok eltávolítása).
        solid = _fill_holes(nonbg)
        filled = cv2.morphologyEx(solid, cv2.MORPH_OPEN, _kernel(dp(cfg.open_dp)))
        filled[:header_bottom] = 0
        filled[composer_top:] = 0
        count, labels, stats, _ = cv2.connectedComponentsWithStats(filled, connectivity=8)

        bubbles_raw: list[tuple[int, Box]] = []
        small: list[tuple[int, Box, float]] = []
        for label in range(1, count):
            x, y, bw, bh, area = (int(v) for v in stats[label])
            ratio = area / float(bw * bh)
            touches = y <= header_bottom + dp(cfg.partial_edge_tol_dp) or \
                y + bh >= composer_top - dp(cfg.partial_edge_tol_dp)
            min_h = dp(cfg.min_partial_h_dp) if touches else dp(cfg.min_bubble_h_dp)
            # A nézetablak szélén levágott rövid darabnál a lekerekített sarkok
            # aránya nagy, ezért ott kisebb kitöltöttség is elfogadható.
            min_ratio = cfg.min_partial_fill_ratio if touches else cfg.min_fill_ratio
            # Reakciónyi elem soha nem buborék: egy levágott buborék alól a
            # nézetablak szélén maradt reakció-pirula különben buboréknak
            # látszana (M3 mérés, tömörített videón talált hiba).
            reaction_sized = (bw <= dp(cfg.reaction_max_w_dp)
                              and bh <= dp(cfg.reaction_max_h_dp))
            if (bh >= min_h and bw >= dp(cfg.min_bubble_w_dp) and ratio >= min_ratio
                    and not reaction_sized):
                bubbles_raw.append((label, (x, y, bw, bh)))
            else:
                small.append((label, (x, y, bw, bh), ratio))

        bubbles: list[BubbleRegion] = []
        bubble_labels = np.zeros(count, bool)
        for label, _box in bubbles_raw:
            bubble_labels[label] = True
        in_bubble = bubble_labels[labels]
        for label, box in sorted(bubbles_raw, key=lambda item: item[1][1]):
            region = self._analyze_bubble(image, labels == label, solid > 0, box, viewport,
                                          dp, w)
            if region is not None:
                reaction = None if region.partial_bottom else self._find_reaction(
                    diff_bg, in_bubble, box, composer_top, dp)
                bubbles.append(_replace(region, reaction=reaction))

        bubbles = self._attach_small(bubbles, small, dp, w)
        date_seps = self._date_separators(nonbg, bubbles, viewport, dp, w)

        if not bubbles:
            warnings.append("no_bubbles")
            return FrameLayout(self.name, self.version, "unsupported", theme, viewport, header,
                               composer, (), tuple(date_seps), tuple(warnings))
        unknown = sum(1 for b in bubbles if b.direction == "unknown")
        if unknown / len(bubbles) > cfg.max_unknown_fraction:
            warnings.append("direction_ambiguous")
            status = "unsupported"
        elif unknown:
            warnings.append("some_direction_unknown")
            status = "uncertain"
        else:
            status = "supported"
        return FrameLayout(self.name, self.version, status, theme, viewport, header, composer,  # type: ignore[arg-type]
                           tuple(bubbles), tuple(date_seps), tuple(warnings))

    # --- fejléc és beviteli sáv -------------------------------------------------

    def _find_header(self, nonbg: Mask, dp: Px) -> int:
        """A fejléc alsó határa (0, ha nincs felismerhető fejléc).

        A felső sávban (``header_search_frac``) a tartalmas sorokat keressük. A
        ``header_min_dp`` előtti hézagokat (állapotsor és eszköztár között)
        átlépjük; az első ezutáni hézag zárja a fejlécet, a határ a hézagon
        belül legfeljebb ``header_gap_dp``-vel lejjebb van.
        """
        cfg = self.config
        to_px = dp
        h = nonbg.shape[0]
        limit = int(h * cfg.header_search_frac)
        rows = nonbg[:limit].mean(axis=1) > 0.003
        if not rows[: to_px(cfg.header_min_dp)].any():
            return 0
        last = None
        i = 0
        while i < limit:
            if rows[i]:
                last = i
                i += 1
                continue
            j = i
            while j < limit and not rows[j]:
                j += 1
            if last is not None and last >= to_px(cfg.header_min_dp):
                return min(last + 1 + to_px(cfg.header_gap_dp), j)
            i = j
        return 0

    def _find_composer(self, nonbg: Mask, dp: Px) -> int:
        """A beviteli sáv felső határa (a kép magassága, ha nincs)."""
        cfg = self.config
        to_px = dp
        h = nonbg.shape[0]
        start = int(h * (1 - cfg.composer_search_frac))
        rows = nonbg[start:].mean(axis=1) > 0.003
        if not rows[-1] and not rows[-to_px(30):].any():
            return int(h)
        # Alulról felfelé az első (legalsó) tartalomblokk teteje.
        i = len(rows) - 1
        while i >= 0 and not rows[i]:
            i -= 1
        while i >= 0 and rows[i]:
            i -= 1
        block_top = start + i + 1
        gap = 0
        while i >= 0 and not rows[i] and gap < to_px(cfg.composer_gap_dp):
            gap += 1
            i -= 1
        return block_top - gap

    # --- egy buborék elemzése ---------------------------------------------------

    def _analyze_bubble(self, image: BgrImage, component: Mask, solid: Mask, box: Box,
                        viewport: Box, dp: Px, width: int) -> BubbleRegion | None:
        """Irány, csonkoltság és alrégiók egy buborék-komponenshez."""
        cfg = self.config
        to_px = dp
        x, y, bw, bh = box
        crop = image[y:y + bh, x:x + bw]
        interior = component[y:y + bh, x:x + bw]

        # Irány: margóhoz igazodás (geometria); a szín nem dönt.
        left_gap, right_gap = x, width - (x + bw)
        direction: Direction = "unknown"
        if (right_gap <= to_px(cfg.edge_margin_max_dp)
                and left_gap >= to_px(cfg.min_opposite_gap_dp)):
            direction = "outgoing"
        elif (left_gap <= to_px(cfg.avatar_edge_margin_max_dp)
              and right_gap >= to_px(cfg.min_opposite_gap_dp)):
            direction = "incoming"

        # Csonkoltság: a nézetablak szélét érinti ÉS egyenes (nem lekerekített) a széle.
        vx, vy, vw, vh = viewport
        tol = to_px(cfg.partial_edge_tol_dp)
        # Az egyenességet a nyitás ELŐTTI (lyukkitöltött) maszkon mérjük: a
        # nyitás az elvágott sarkokat is lekerekítené. Lekerekített (18 dp)
        # sarkú, nem csonkolt buborék szélső sora ennél jóval rövidebb.
        solid_crop = solid[y:y + bh, x:x + bw]
        top_row = _row_extent(solid_crop[0]) if bh else 0.0
        bottom_row = _row_extent(solid_crop[-1]) if bh else 0.0
        partial_top = y <= vy + tol and top_row >= cfg.straight_edge_min
        partial_bottom = y + bh >= vy + vh - tol and bottom_row >= cfg.straight_edge_min

        # Kitöltőszín: a komponens pixeleinek leggyakoribb kvantált színe.
        # A szél élsimított (kevert színű) pixelei hamis „szövegnek” látszanának,
        # ezért a belső elemzés 2 dp-vel befelé erodált területen fut.
        inner = _erode(interior, 2 * to_px(cfg.inner_margin_dp) + 1)
        # Kitöltőszín a buborék szélső gyűrűjéből: nagy képcsatolmány esetén
        # is a buborék saját színét adja (a kép belül, a gyűrűn kívül van).
        ring = interior & ~_erode(interior, 2 * to_px(cfg.ring_dp) + 1)
        pix = crop[ring] if ring.any() else crop[interior]
        fill = _mode_color(pix) if pix.size else (0, 0, 0)
        diff_fill = _color_diff(crop, fill)

        # Alrégiók: a kitöltéstől eltérő, vastag összefüggő területek.
        # Csak nyitás: a zárás a sűrű bekezdés betűit tömör blokká olvasztaná,
        # amely hamisan „csatolmánynak” látszana. Az idézetdoboz és a kép
        # eleve tömör, ezért a nyitást túléli; a vékony betűvonások nem.
        raw_regions = ((diff_fill > cfg.region_delta) & inner).astype(np.uint8)
        region_mask = cv2.morphologyEx(raw_regions, cv2.MORPH_OPEN,
                                       _kernel(to_px(cfg.region_open_dp)))
        quote: Box | None = None
        attachment: Box | None = None
        excluded = np.zeros(interior.shape, bool)
        n, lab, st, _ = cv2.connectedComponentsWithStats(region_mask, connectivity=8)
        for k in range(1, n):
            rx, ry, rw, rh, area = (int(v) for v in st[k])
            if rh < to_px(cfg.region_min_h_dp) or rw < cfg.region_min_w_frac * bw:
                continue
            sub = crop[ry:ry + rh, rx:rx + rw]
            # Az alrégió saját alapszíne: a teljes terület leggyakoribb színe (a
            # szélső sávos háttérbecslés itt hibás lenne: az idézet bal szélén
            # színes sáv van).
            sub_fill = _mode_color(sub) if sub.size else fill
            uniform = float((_color_diff(sub, sub_fill) <= cfg.region_delta).mean())
            target = (rx + x, ry + y, rw, rh)
            if uniform >= cfg.quote_uniform_min and quote is None:
                quote = target
            elif uniform < cfg.quote_uniform_min and attachment is None:
                attachment = target
            else:
                continue
            # A nyitás pár pixellel szűkíti a területet; a kizárást ennyivel
            # bővítjük, különben a kép széle hamis szövegnek látszana.
            m = to_px(cfg.region_open_dp) // 2 + 1
            excluded[max(0, ry - m):ry + rh + m, max(0, rx - m):rx + rw + m] = True

        # Szöveg: a kitöltéssel erősen kontrasztos pixelek, az alrégiókon kívül.
        text = (diff_fill > cfg.text_delta) & inner & ~excluded
        lines_y = _bands(text.any(axis=1), to_px(cfg.line_merge_gap_dp))
        lines: list[Box] = []
        colors: list[npt.NDArray[np.float64]] = []
        for top, bottom in lines_y:
            band = text[top:bottom]
            bbox = _bbox_of(band, x, y + top)
            if bbox is None or bbox[3] < 3:
                continue
            lines.append(bbox)
            colors.append(np.median(crop[top:bottom][band].astype(np.float64), axis=0))
        if not lines and attachment is None and not (partial_top or partial_bottom):
            # Szöveg és csatolmány nélküli, teljes kitöltött felület nem
            # üzenetbuborék (pl. gomb): nem jelentünk hamis buborékot. A
            # nézetablak szélén levágott darab viszont buborék akkor is, ha
            # olvasható szöveg nem látszik belőle (a forráskapcsolat miatt fontos).
            return None

        # Csonkolt tetejű buboréknál a feladócímke (felül) nem állapítható meg,
        # csonkolt aljúnál a lábléc (alul) – ilyenkor nem jelölünk semmit,
        # hogy egy levágott törzssor ne minősüljön címkének/láblécnek.
        sender: Box | None = None
        # Teljes buborékban legalább címke + törzs + lábléc (3 sor) kell; csonkolt
        # aljúnál nincs lábléc, ott 2 sor is elég.
        needed = 1 if partial_bottom else 3
        if direction == "incoming" and len(lines) >= needed and not partial_top:
            rest = colors[1:-1] if not partial_bottom and len(colors) > 2 else colors[1:]
            others = np.median(np.array(rest), axis=0) if rest else colors[0]
            first = colors[0]
            chroma = float(np.max(first) - np.min(first))
            if (float(np.max(np.abs(first - others))) > cfg.sender_color_delta
                    or (len(colors) == 1 and chroma > cfg.sender_color_delta)):
                sender = lines.pop(0)
                colors.pop(0)

        footer: Box | None = None
        if lines and not partial_bottom:
            # Viszonyítási magasság: a levágott felső élhez érő (félbevágott)
            # sorok nélkül; ha nincs ép törzssor, a magasságot nem korlátozzuk.
            edge = y + to_px(cfg.partial_edge_tol_dp)
            body = [ln[3] for ln in lines[:-1] if not (partial_top and ln[1] <= edge)]
            max_h = float(max(body)) if body else float('inf')
            last = lines[-1]
            ly0 = last[1] - y
            band = text[ly0:ly0 + last[3]]
            clusters = _bands(band.any(axis=0), to_px(cfg.footer_cluster_gap_dp))
            if clusters:
                cx0, cx1 = clusters[-1]
                cluster = band[:, cx0:cx1]
                cb = _bbox_of(cluster, x + cx0, last[1])
                # A lábléc (idő, kézbesítési jelzés) a buborék jobb alsó sarkához
                # igazodik, a törzsszöveg balra zárt. A magasság önmagában nem
                # elég: alsó szár nélküli törzssor ugyanakkora, mint az idő
                # (M3 mérés során talált hiba).
                if cb is not None:
                    near_right = (x + bw) - (cb[0] + cb[2]) <= to_px(cfg.footer_right_dp)
                    detached = len(clusters) > 1 or cb[0] - x >= cfg.footer_min_left_frac * bw
                    # A legmagasabb törzssorhoz mérünk: csonkolt tetejű buborékban az
                    # első (félbevágott) sor alacsony, a medián félrevezető lenne.
                    not_taller = cb[3] <= 1.1 * max_h
                    if near_right and detached and not_taller:
                        footer = cb
                        if len(clusters) == 1:
                            lines.pop()
                    elif (len(lines) >= 2 and body
                          and (x + bw) - (last[0] + last[2]) <= to_px(cfg.footer_right_dp)
                          and _left_half_height(band, last[0] - x, last[2])
                          <= cfg.footer_small_frac * max_h):
                        # Keskeny buborék (pl. „OK”): a külön sorban álló lábléc a
                        # legszélesebb sor, így a bal széle egybeesik a törzsszövegével,
                        # és a „leválás” próba nem teljesül. Ilyenkor a jobbra zárt
                        # utolsó sort akkor tekintjük láblécnek, ha a betűi a
                        # legmagasabb törzssornál érezhetően kisebbek (a lábléc
                        # kisebb betűmérettel készül). A magasságot a sor bal felén
                        # mérjük: ott az idő számjegyei állnak, a jobb oldali
                        # kézbesítési pipák magasabbak lehetnek a számjegyeknél.
                        # Különben az idő és a kézbesítési jelzés a törzsszövegbe
                        # olvadna (M5 mérés során talált hiba: „OK\n10:15 ✓✓”).
                        footer = last
                        lines.pop()

        return BubbleRegion(
            bbox=box, direction=direction, partial_top=partial_top, partial_bottom=partial_bottom,
            text_lines=tuple(lines), quote=quote, footer=footer, sender=sender,
            attachment=attachment, fill_bgr=fill,
        )

    # --- reakció ---------------------------------------------------------------

    def _find_reaction(self, diff_bg: npt.NDArray[np.int16], in_bubble: Mask, box: Box,
                       limit: int, dp: Px) -> Box | None:
        """Reakció-jelölés keresése a buborék alsó éle körül.

        A reakció „pirulája” a háttérhez nagyon közeli színű lehet (világos
        témában ≈ 12 egység), ezért itt kisebb, helyi küszöböt használunk. Csak
        a buborék alsó éléhez *tapadó* (legfeljebb 4 dp-re kezdődő) elemek
        számítanak; a lejjebb kezdődő dátum vagy következő buborék nem.

        Args:
            diff_bg: Pixelenkénti eltérés a háttértől.
            in_bubble: Igaz ott, ahol valamely buborék-komponens van.
            box: A buborék bbox-a.
            limit: A nézetablak alja (beviteli sáv teteje).
            dp: dp → px átváltó.

        Returns:
            A reakció bbox-a, vagy ``None``.
        """
        cfg = self.config
        x, y, w, h = box
        bottom = y + h
        top = max(y, bottom - dp(cfg.reaction_attach_dp))
        end = min(limit, bottom + dp(cfg.reaction_search_dp))
        if end <= top:
            return None
        # A buborék 2 dp-es környezete kimarad: a tömörítés gyűrűzése a buborék
        # éle mentén különben hamis „reakciót” adna.
        near = cv2.dilate(in_bubble[top:end, x:x + w].astype(np.uint8),
                          _kernel(2 * dp(2) + 1)) > 0
        window = (diff_bg[top:end, x:x + w] > cfg.reaction_delta) & ~near
        n, _lab, st, _ = cv2.connectedComponentsWithStats(window.astype(np.uint8), connectivity=8)
        parts: list[Box] = []
        for k in range(1, n):
            cx, cy, cw, ch, area = (int(v) for v in st[k])
            if area < dp(3) ** 2 or top + cy > bottom + dp(4):
                continue
            parts.append((x + cx, top + cy, cw, ch))
        if not parts:
            return None
        x0 = min(p[0] for p in parts)
        y0 = min(p[1] for p in parts)
        x1 = max(p[0] + p[2] for p in parts)
        y1 = max(p[1] + p[3] for p in parts)
        if y1 - y0 > dp(cfg.reaction_max_h_dp) or x1 - x0 > dp(cfg.reaction_max_w_dp):
            return None
        return (x0, y0, x1 - x0, y1 - y0)

    # --- kis elemek: avatar ----------------------------------------------------

    def _attach_small(self, bubbles: list[BubbleRegion], small: list[tuple[int, Box, float]],
                      dp: Px, width: int) -> list[BubbleRegion]:
        """A kis kitöltött elemeket (reakció, avatar) a megfelelő buborékhoz rendeli."""
        cfg = self.config
        to_px = dp
        result = list(bubbles)
        for _label, (x, y, w, h), ratio in small:
            aspect = w / float(h) if h else 0.0
            # Avatar: kör (kitöltöttség ≈ π/4), a bal oldalon.
            if (0.8 <= aspect <= 1.25 and 0.65 <= ratio <= 0.9
                    and h <= to_px(cfg.avatar_max_dp) and x < width * 0.2):
                for i, bubble in enumerate(result):
                    bx, by, bw, bh = bubble.bbox
                    if bubble.direction == "incoming" and abs((by + bh) - (y + h)) <= to_px(8) \
                            and x + w <= bx:
                        result[i] = _replace(bubble, avatar=(x, y, w, h))
                        break
        return result

    # --- dátumelválasztó ---------------------------------------------------------

    def _date_separators(self, nonbg: Mask, bubbles: list[BubbleRegion], viewport: Box,
                         dp: Px, width: int) -> list[Box]:
        """Középre igazított, buborékon kívüli rövid szövegek a nézetablakban."""
        cfg = self.config
        to_px = dp
        vx, vy, vw, vh = viewport
        mask = nonbg[vy:vy + vh].copy()
        for bubble in bubbles:
            for box in (bubble.bbox, bubble.reaction, bubble.avatar):
                if box is None:
                    continue
                bx, by, bw, bh = box
                mask[max(0, by - vy - 2):by - vy + bh + 2, max(0, bx - 2):bx + bw + 2] = False
        merged = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE,
                                  cv2.getStructuringElement(cv2.MORPH_RECT,
                                                            (to_px(8), to_px(3))))
        n, _lab, st, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
        # 1. Jelölt komponensek (sormagasság szerint), majd egy sorba eső,
        #    közeli komponensek összevonása: a „2026. 11. 28.” szavai közti köz
        #    nagyobb lehet a zárás kernelénél (M8 benchmark: a dátum két
        #    régióra esett, így a teljes dátum nem volt felismerhető).
        parts = [tuple(int(v) for v in st[k][:4]) for k in range(1, n)
                 if to_px(4) <= int(st[k][3]) <= to_px(cfg.date_max_h_dp)]
        parts.sort(key=lambda b: (b[1], b[0]))
        lines: list[list[int]] = []
        for x, y, w, h in parts:
            for line in lines:
                lx, ly, lw, lh = line
                overlap = min(ly + lh, y + h) - max(ly, y)
                gap = max(x - (lx + lw), lx - (x + w))
                if overlap >= 0.5 * min(lh, h) and gap <= to_px(cfg.date_word_gap_dp):
                    nx, ny = min(lx, x), min(ly, y)
                    line[:] = [nx, ny, max(lx + lw, x + w) - nx, max(ly + lh, y + h) - ny]
                    break
            else:
                lines.append([x, y, w, h])
        # 2. Szűrés: középre igazított, nem a nézetablak szélén, megfelelő méret.
        found: list[Box] = []
        for x, y, w, h in lines:
            centred = abs((x + w / 2) - width / 2) <= cfg.date_center_tol_frac * width
            # A nézetablak szélét érintő folt nem dátum: csonkolt, OCR-je
            # megbízhatatlan, és többnyire egy levágott buborék maradéka (M8
            # benchmark: 2×9 px-es szilánk „dátumként” szegmenstörést okozott).
            touches_edge = y <= 0 or y + h >= vh
            size_ok = h <= to_px(cfg.date_max_h_dp) and to_px(cfg.date_min_w_dp) <= w < width * 0.6
            if centred and not touches_edge and size_ok:
                found.append((x, y + vy, w, h))
        return sorted(found, key=lambda b: b[1])


def _replace(bubble: BubbleRegion, **changes: object) -> BubbleRegion:
    """Egy buborék másolata a megadott mezők cseréjével."""
    from dataclasses import replace

    return replace(bubble, **changes)  # type: ignore[arg-type]
