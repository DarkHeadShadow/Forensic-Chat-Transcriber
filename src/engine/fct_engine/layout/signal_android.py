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
ADAPTER_VERSION = "0.3.2"

#: Logikai maszk / címketömb típusok.
Mask = npt.NDArray[np.bool_]

#: dp → pixel átváltó (a képszélességből számolt sűrűséggel).
Px = Callable[[float], int]


@dataclass(frozen=True)
class SignalLayoutConfig:
    """A buborékos adapterek küszöbei (dp vagy arány; lásd profiles/*/README.md).

    A mezők többsége a Signal-modellből származik (M3). Az M9-ben bevezetett
    messenger-függő kapcsolók (tapéta, tömör fejléc, lábléc helye, dátum-
    pirula) alapértéke KIKAPCSOLT, így a Signal adapter viselkedése nem
    változik; a WhatsApp és a Viber profil kapcsolja be őket.
    """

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
    #: A legalsó tartalomsáv ennél alacsonyabban rendszersávnak (Android
    #: navigációs gombok, gesztuscsík) számít, ha fölötte magasabb sáv áll;
    #: a beviteli sáv ekkor a fölötte lévő sáv.
    system_bar_max_h_dp: float = 32.0
    #: A képernyő bal vagy jobb szélét érintő, ennél nem nagyobb (szélesség és
    #: magasság) elem lebegő rátét (rendszer-gomb), nem buborék: a buborékoknak
    #: mindig van oldalmargójuk. 0 = kikapcsolva.
    edge_overlay_max_dp: float = 56.0
    #: Középre igazított, mindkét oldalon szabad, ennél nem magasabb kitöltött
    #: felület a lebegő (ragadós) dátumcímke, nem buborék. Nem lesz
    #: dátumelválasztó sem: görgetéskor nem a tartalommal mozog. 0 = kikapcsolva.
    floating_pill_max_h_dp: float = 0.0
    #: Buborék nélküli nagy emojik sorának felismerése egy üzenetként.
    emoji_rows: bool = False
    #: Egy nagy emoji legkisebb és legnagyobb magassága.
    emoji_min_dp: float = 46.0
    emoji_max_dp: float = 100.0
    #: Egy soron belüli emojik legnagyobb vízszintes köze.
    emoji_gap_dp: float = 32.0
    #: Az emoji-sor igazodó szélének legnagyobb távolsága a képernyő szélétől.
    emoji_margin_dp: float = 64.0
    #: Az emoji foltjának legalább ekkora hányada telített színű, és a
    #: befoglalót legfeljebb ennyire tölti ki (a buborék ennél teltebb).
    emoji_saturated_frac: float = 0.35
    emoji_max_fill: float = 0.9
    #: A szöveg nélküli, bizonytalan irányú elem (törmelék) nem teszi
    #: ``unsupported``-tá a képkockát, ha van ismert irányú buborék is.
    tolerate_textless_unknown: bool = False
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
    # --- M9: messenger-függő kapcsolók (alapérték: a Signal-viselkedés) -------
    #: Mintás háttér (pl. WhatsApp „doodle” tapéta) vékony vonalainak
    #: eltávolítása ekkora nyitással; 0 = egyszínű háttér, nincs szűrés.
    wallpaper_open_dp: float = 0.0
    #: Tapétánál a minta egy vonala hidat képezhet a buborék és a hozzá tapadó
    #: elem (reakció, farok) között. Ekkora nyitás „magjához” vágjuk a nagy
    #: komponenseket (a kiálló, keskeny részeket leválasztjuk); 0 = kikapcsolva.
    detach_open_dp: float = 0.0
    #: A fejléc tömör, teljes szélességű színes sáv (nem a háttér színén áll).
    header_solid: bool = False
    #: Tömör fejlécnél a sor legalább ekkora hányada fejlécszínű.
    header_solid_frac: float = 0.9
    #: A lábléc (idő, pipák) az utolsó szövegsor végén, ugyanabban a sorban
    #: állhat (WhatsApp); a törzssor befoglalója ilyenkor a lábléc nélküli rész.
    footer_inline: bool = False
    #: A lábléc a buborékon KÍVÜL, mellette áll (Viber): kimenőnél balra,
    #: bejövőnél jobbra, a buborék aljához igazítva.
    footer_outside: bool = False
    #: Külső láblécnél a keresési sáv szélessége a buborék mellett.
    footer_outside_max_dp: float = 80.0
    #: Külső láblécnél a keresési sáv magassága a buborék aljától felfelé.
    footer_outside_h_dp: float = 24.0
    #: Külső láblécnél a buborék és az idő közti legnagyobb távolság.
    footer_outside_gap_dp: float = 16.0
    #: A buborékjelöltek szűrésénél a „reakció méretű” elem magassági határa;
    #: 0 = ``reaction_max_h_dp``. Ahol az egysoros buborék alig magasabb a
    #: reakció-pirulánál (WhatsApp), szűkebb határ kell, mint a reakció-
    #: keresésnél (ott a talált terület a gyűrű miatt magasabb lehet).
    reaction_shape_max_h_dp: float = 0.0
    #: A nézetablak szélén levágott jelölt legkisebb szélessége; 0 =
    #: ``min_bubble_w_dp``. Ahol a teljes buborék keskeny lehet (Viber), a
    #: levágott avatar-félkör ne minősüljön csonkolt buboréknak (M9 mérés).
    min_partial_w_dp: float = 0.0
    #: A dátumelválasztó kitöltött „pirula” (nem csupasz szöveg): a középre
    #: igazított, alacsony kitöltött felület nem buborék.
    date_pill: bool = False

    def __post_init__(self) -> None:
        """Alapvető tartomány-ellenőrzés.

        Raises:
            InputError: Negatív méret vagy 0–1 tartományon kívüli arány esetén.
        """
        bad = [f.name for f in fields(self) if float(getattr(self, f.name)) < 0]
        for name in ("min_bg_fraction", "min_fill_ratio", "min_partial_fill_ratio",
                     "region_min_w_frac",
                     "quote_uniform_min", "footer_min_left_frac", "footer_small_frac",
                     "date_center_tol_frac", "header_solid_frac",
                     "max_unknown_fraction", "header_search_frac", "composer_search_frac",
                     "emoji_saturated_frac", "emoji_max_fill"):
            if not 0.0 <= float(getattr(self, name)) <= 1.0:
                bad.append(name)
        if bad:
            raise InputError("layout_config_invalid", "Érvénytelen layout-konfiguráció.",
                             {"fields": sorted(set(bad))})

    def to_dict(self) -> dict[str, object]:
        """Szótár (audit és konfiguráció-hash számára)."""
        return asdict(self)


#: Messenger-független név ugyanarra a konfigurációs típusra (M9).
BubbleLayoutConfig = SignalLayoutConfig


def layout_config_from_mapping(data: object,
                               defaults: SignalLayoutConfig | None = None) -> SignalLayoutConfig:
    """Profil ``layout`` szakaszából konfigurációt készít (szigorú kulcsellenőrzéssel).

    Args:
        data: A profil ``layout`` szakasza.
        defaults: A hiányzó kulcsok értékei (``None``: a Signal-alapértékek);
            a WhatsApp/Viber adapter a saját alapértékeit adja át.

    Raises:
        InputError: Nem objektum, ismeretlen kulcs, rossz típusú érték.
    """
    from dataclasses import replace

    if not isinstance(data, dict):
        raise InputError("layout_config_invalid", "A layout szakasz nem objektum.")
    known = {f.name: f for f in fields(SignalLayoutConfig)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise InputError("layout_config_unknown_key", "Ismeretlen layout-kulcs.",
                         {"keys": unknown})
    values: dict[str, int | float | bool] = {}
    for key, raw in data.items():
        if known[key].type == "bool":
            # Kapcsoló: csak valódi JSON logikai érték (a 0/1 elgépelés lehet).
            if not isinstance(raw, bool):
                raise InputError("layout_config_type", "Logikai érték szükséges.",
                                 {"key": key})
        elif isinstance(raw, bool) or not isinstance(raw, int | float):
            raise InputError("layout_config_type", "Nem szám érték.", {"key": key})
        elif known[key].type == "int" and not isinstance(raw, int):
            raise InputError("layout_config_type", "Egész szám szükséges.", {"key": key})
        values[key] = raw
    return replace(defaults or SignalLayoutConfig(), **values)  # type: ignore[arg-type]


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


def _add_enclosed_holes(solid: npt.NDArray[np.uint8], raw: Mask, min_h: int, min_w: int,
                        min_hole_h: int, min_hole_w: int) -> npt.NDArray[np.uint8]:
    """A szűretlen maszk lyukait hozzáadja, ha egy buborékméretű komponensen belül vannak (M9).

    Világos WhatsApp-témában az idézetdoboz színe alig tér el a háttértől, így
    csak a buborék keskeny (≈ 5 dp) kerete zárja körbe. A tapétaszűrő nyitás ezt
    a keretet elvékonyíthatja, a lyuk „kinyílik”, és a buborék idézetes része
    leválik (M9 harmadik kör). Ezért a lyukakat a szűrés ELŐTTI maszkon keressük,
    ahol a keret ép. A tapéta zárt mintaalakzatai (kör, négyzet) is lyukat adnak,
    ezért csak azt a lyukat vesszük hozzá, amely teljesen egy buborékméretű
    (legalább ``min_h`` × ``min_w``) komponens befoglalóján belül van.

    Args:
        solid: A szűrt maszk lyukkitöltött alakja (0/1).
        raw: A tapétaszűrés előtti „nem háttér” maszk.
        min_h: A buborék legkisebb magassága pixelben.
        min_w: A buborék legkisebb szélessége pixelben.
        min_hole_h: A hozzáadható lyuk legkisebb magassága pixelben.
        min_hole_w: A hozzáadható lyuk legkisebb szélessége pixelben.

    Returns:
        A kiegészített 0/1 maszk.
    """
    holes = (_fill_holes(raw) > 0) & ~raw
    if not holes.any():
        return solid
    count, _labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    big = [tuple(int(v) for v in stats[k][:4]) for k in range(1, count)
           if stats[k][3] >= min_h and stats[k][2] >= min_w]
    if not big:
        return solid
    out = solid.copy()
    n, hole_labels, hole_stats, _ = cv2.connectedComponentsWithStats(
        holes.astype(np.uint8), connectivity=4)
    for k in range(1, n):
        hx, hy, hw, hh, _area = (int(v) for v in hole_stats[k])
        # Csak idézetnyi lyuk: a reakció-pirula keskeny gyűrűje is zárt lyuk, de
        # azt hozzáadva a pirula a buborékhoz forrna (M9 mérés).
        if hh < min_hole_h or hw < min_hole_w:
            continue
        for bx, by, bw, bh in big:
            if bx <= hx and by <= hy and hx + hw <= bx + bw and hy + hh <= by + bh:
                out[hole_labels == k] = 1
                break
    return out


def _detach_protrusions(filled: npt.NDArray[np.uint8], size: int,
                        regrow: int) -> npt.NDArray[np.uint8]:
    """A nagy komponensekről leválasztja a keskeny, kiálló részeket (M9, tapéta).

    Abból a komponensből, amelynek legalább a fele a ``size`` átmérőjű
    nyitást túlélő „mag”, csak a mag sortartományába eső rész marad meg; a
    többi (kicsi vagy keskeny) komponens érintetlen. Így a buborék alá
    kilógó, egy tapétavonallal hozzátapadt reakció-pirula leválik, a kis
    elemek (pirula, avatar, a nézetablak szélén levágott keskeny
    buborékszelet) viszont megmaradnak.

    Args:
        filled: 0/1 kitöltött-felület maszk.
        size: A nyitás (páratlan) átmérője pixelben.
        regrow: A sortartomány ráhagyása (kétszerese) pixelben: a nyitás a
            buborék lekerekített felső és alsó sorait is „lecsípné”.

    Returns:
        A módosított 0/1 maszk.
    """
    core = cv2.morphologyEx(filled, cv2.MORPH_OPEN, _kernel(size),
                            borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
    count, raw_labels = cv2.connectedComponents(filled, connectivity=8)
    labels = np.asarray(raw_labels, np.int64)
    # Csak ott vágunk, ahol a mag a komponens nagyobb része: egy alig a nyitás
    # méreténél magasabb kis buboréknak apró „magja” van, és arra zsugorodna
    # (M9 benchmark: a sorozatkezdő „OK” buborék így veszett el).
    core_area = np.bincount(labels[core], minlength=count)
    area = np.bincount(labels.ravel(), minlength=count)
    has_core = core_area >= 0.5 * area
    has_core[0] = False
    # Megtartjuk a komponens minden pixelét a mag SORTARTOMÁNYÁN belül (± fél
    # ``regrow``), és csak az alatta / felette kilógó részt vágjuk le. A mag
    # alakja maga nem jó határ: a reakció-pirula háttérszínű gyűrűje bevág a
    # buborék aljába, ott a buborék alacsonyabb a nyitásnál, és a buborék
    # bevágáson túli része elveszne (M9 benchmark: a kimenő buborék jobb vége
    # levágódott, az irány „ismeretlen” lett).
    # Oszloponként: ahol a komponensnek van magja, a mag adott oszlopbeli
    # sortartománya a határ (így a pirula alatti oszlopokban a pirula leválik);
    # ahol nincs (a bevágáson túli rész, lekerekített végek), a komponens
    # magjának teljes sortartománya.
    h, w = filled.shape
    ys, xs = np.nonzero(core)
    owner = labels[ys, xs]
    top = np.full(count, h, np.int64)
    bottom = np.full(count, -1, np.int64)
    np.minimum.at(top, owner, ys)
    np.maximum.at(bottom, owner, ys)
    col_top = np.full((count, w), h, np.int64)
    col_bottom = np.full((count, w), -1, np.int64)
    np.minimum.at(col_top, (owner, xs), ys)
    np.maximum.at(col_bottom, (owner, xs), ys)
    missing = col_bottom < 0
    col_top = np.where(missing, top[:, None], col_top)
    col_bottom = np.where(missing, bottom[:, None], col_bottom)
    margin = regrow // 2
    rows = np.arange(h)[:, None]
    cols = np.arange(w)[None, :]
    inside = (rows >= col_top[labels, cols] - margin) & \
        (rows <= col_bottom[labels, cols] + margin)
    keep = ~has_core[labels] | inside
    return np.asarray(filled.astype(bool) & keep, np.uint8)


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
            config: Küszöbök; ``None`` esetén az adapter saját alapértékei.
        """
        self.config = config or self.default_config()

    @classmethod
    def default_config(cls) -> SignalLayoutConfig:
        """Az adapter alapértelmezett küszöbei (a leszármazott felülírja)."""
        return SignalLayoutConfig(floating_pill_max_h_dp=44.0, emoji_rows=True,
                                  tolerate_textless_unknown=True)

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
        raw_nonbg = nonbg
        if cfg.wallpaper_open_dp > 0:
            # Mintás tapéta (M9, WhatsApp): a minta vékony vonalakból áll, a
            # buborék, a fejléc, a dátum-pirula és a reakció viszont tömör
            # felület. Nyitással a vonalak eltűnnek, a tömör felületek
            # megmaradnak; a háttértől való eltérést is csak ott tartjuk meg
            # (különben a reakciókeresés a mintát „reakciónak” látná).
            # A képen kívüli terület háttér (0): az OpenCV alapértéke szerint
            # kitöltött lenne, és a kép szélén a minta vonalai megmaradnának
            # (M9 mérés: a legalsó sorokban maradt minta „beviteli sávnak” tűnt).
            # Páratlan méretű (szimmetrikus) elem: páros méretnél a nyitás egy
            # pixellel eltolódik, és a fejléc „lecsúszik” a nézetablakba.
            size = 2 * (dp(cfg.wallpaper_open_dp) // 2) + 1
            opened = cv2.morphologyEx(nonbg.astype(np.uint8), cv2.MORPH_OPEN, _kernel(size),
                                      borderType=cv2.BORDER_CONSTANT, borderValue=0) > 0
            nonbg = np.asarray(opened)
            diff_bg = np.where(nonbg, diff_bg, 0).astype(np.int16)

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
        if cfg.header_solid:
            # Tömör fejlécnél a fejléc a lyukkitöltés ELŐTT kimarad: a fejléchez
            # érő, felül levágott buborékkal együtt különben zárt területet
            # alkotna, amelyet a kitöltés tömör felületté tenne (M9 mérés).
            masked = nonbg.copy()
            masked[:header_bottom] = False
            # A nézetablak első és utolsó sora a lyukkitöltés idejére „zárt”: a
            # szélen levágott buborék háttérszínű idézete (sötét téma) különben
            # nyitott „U” alakot adna, és a buborék felső része elveszne (M9
            # benchmark). A buborékok közti háttér a képernyő oldalmargóin át
            # összefügg, ezért az nem záródik be.
            edges = [r for r in (header_bottom, composer_top - 1) if 0 <= r < h]
            for row in edges:
                masked[row] = True
            solid = _fill_holes(masked)
            for row in edges:
                solid[row] = nonbg[row]
            if cfg.wallpaper_open_dp > 0:
                raw = raw_nonbg.copy()
                raw[:header_bottom] = False
                solid = _add_enclosed_holes(solid, raw, dp(cfg.min_bubble_h_dp),
                                            dp(cfg.min_bubble_w_dp), dp(12), dp(24))
        else:
            solid = _fill_holes(nonbg)
        filled = cv2.morphologyEx(solid, cv2.MORPH_OPEN, _kernel(dp(cfg.open_dp)))
        filled[:header_bottom] = 0
        filled[composer_top:] = 0
        if cfg.detach_open_dp > 0:
            filled = _detach_protrusions(np.asarray(filled, np.uint8),
                                         2 * (dp(cfg.detach_open_dp) // 2) + 1,
                                         2 * dp(2) + 1)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(filled, connectivity=8)

        emoji_labels, emoji_rows = self._find_emoji_rows(
            image, np.asarray(labels, np.int32), np.asarray(stats, np.int32), viewport, dp,
            w) if cfg.emoji_rows else (set(), [])
        bubbles_raw: list[tuple[int, Box]] = []
        small: list[tuple[int, Box, float]] = []
        for label in range(1, count):
            if label in emoji_labels:
                continue
            x, y, bw, bh, area = (int(v) for v in stats[label])
            if cfg.floating_pill_max_h_dp and self._is_floating_pill((x, y, bw, bh), w, dp):
                continue
            if cfg.wallpaper_open_dp > 0 and bh > 2:
                # Tapétánál a két buborék közti résben ülő minta „hídcsonkja” a
                # befoglalót megnyújtaná (M9 benchmark: 4,5 dp-es magasság-
                # eltérés → hamis szegmenshatár). A tetején és alján levágjuk a
                # legszélesebb sor 30%-ánál keskenyebb sorokat (valódi buborék
                # szélső sora a lekerekítéssel együtt is ≥ 80%).
                counts = (labels[y:y + bh, x:x + bw] == label).sum(axis=1)
                rows = np.flatnonzero(counts >= 0.3 * counts.max())
                y, bh = y + int(rows[0]), int(rows[-1] - rows[0] + 1)
                area = int(counts[rows[0]:rows[-1] + 1].sum())
            overlay = dp(cfg.edge_overlay_max_dp) if cfg.edge_overlay_max_dp else 0
            if bw <= overlay and bh <= overlay and (x <= dp(1) or x + bw >= w - dp(1)):
                # Lebegő rátét: sem buborék, sem buborékhoz csatolható kis elem.
                continue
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
                              and bh <= dp(cfg.reaction_shape_max_h_dp
                                           or cfg.reaction_max_h_dp))
            if cfg.date_pill and self._is_date_pill((x, y, bw, bh), w, dp):
                # Középre igazított, alacsony kitöltött „pirula” = dátumelválasztó
                # (M9): üzenetbuborék sosem áll középen mindkét oldalán nagy
                # szabad hellyel. A nézetablak szélén levágott pirula sem buborék.
                small.append((label, (x, y, bw, bh), ratio))
                continue
            min_w = dp(cfg.min_partial_w_dp or cfg.min_bubble_w_dp) if touches \
                else dp(cfg.min_bubble_w_dp)
            if (bh >= min_h and bw >= min_w and ratio >= min_ratio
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
                region = _replace(region, reaction=reaction)
                if cfg.footer_outside:
                    region = self._attach_outside_footer(region, nonbg, in_bubble, viewport,
                                                         dp, w)
                bubbles.append(region)

        bubbles = self._attach_small(bubbles, small, dp, w)
        bubbles = sorted(bubbles + emoji_rows, key=lambda b: b.bbox[1])
        date_seps = self._date_separators(nonbg, bubbles, viewport, dp, w)

        if not bubbles:
            warnings.append("no_bubbles")
            return FrameLayout(self.name, self.version, "unsupported", theme, viewport, header,
                               composer, (), tuple(date_seps), tuple(warnings))
        unknown = sum(1 for b in bubbles if b.direction == "unknown")
        counted = unknown
        if cfg.tolerate_textless_unknown and unknown < len(bubbles):
            counted = sum(1 for b in bubbles if b.direction == "unknown" and b.text_lines)
        if counted / len(bubbles) > cfg.max_unknown_fraction:
            warnings.append("direction_ambiguous")
            status = "unsupported"
        elif unknown:
            warnings.append("some_direction_unknown")
            status = "uncertain"
        else:
            status = "supported"
        return FrameLayout(self.name, self.version, status, theme, viewport, header, composer,  # type: ignore[arg-type]
                           tuple(bubbles), tuple(date_seps), tuple(warnings))

    # --- emoji-sorok és lebegő dátumcímke ------------------------------------

    def _is_floating_pill(self, box: Box, width: int, dp: Px) -> bool:
        """Középre igazított, mindkét oldalon szabad, alacsony felület-e."""
        cfg = self.config
        x, _y, bw, bh = box
        centred = abs((x + bw / 2) - width / 2) <= cfg.date_center_tol_frac * width
        free = min(x, width - (x + bw)) >= dp(cfg.min_opposite_gap_dp)
        return centred and free and bh <= dp(cfg.floating_pill_max_h_dp)

    def _find_emoji_rows(self, image: BgrImage, labels: npt.NDArray[np.int32],
                         stats: npt.NDArray[np.int32], viewport: Box, dp: Px,
                         width: int) -> tuple[set[int], list[BubbleRegion]]:
        """Buborék nélküli nagy emojik soronként egy üzenetként.

        Jelölt: közel négyzetes, nem telt (buboréknál ritkább), telített színű
        kitöltött komponens. A nézetablak szélén levágott darab alacsonyabb is
        lehet, de csak teljes méretű társsal együtt vagy az alsó/felső élen.

        Returns:
            (a felhasznált komponens-címkék, a sorokból képzett elemek).
        """
        cfg = self.config
        _vx, vy, _vw, vh = viewport
        tol = dp(cfg.partial_edge_tol_dp)
        saturated = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[..., 1] > 110
        found: list[tuple[int, Box]] = []
        for label in range(1, stats.shape[0]):
            x, y, bw, bh, area = (int(v) for v in stats[label])
            clipped = y <= vy + tol or y + bh >= vy + vh - tol
            low = dp(12) if clipped else dp(cfg.emoji_min_dp)
            if not (low <= bh <= dp(cfg.emoji_max_dp)
                    and dp(cfg.emoji_min_dp) <= bw <= dp(cfg.emoji_max_dp)):
                continue
            if area > cfg.emoji_max_fill * bw * bh or (not clipped and bw > 1.6 * bh):
                continue
            own = labels[y:y + bh, x:x + bw] == label
            if float(saturated[y:y + bh, x:x + bw][own].mean()) < cfg.emoji_saturated_frac:
                continue
            found.append((label, (x, y, bw, bh)))
        rows: list[list[tuple[int, Box]]] = []
        for label, box in sorted(found, key=lambda item: item[1][0]):
            x, y, _bw, bh = box
            for row in rows:
                _l, (lx, ly, lw, lh) = row[-1]
                if min(ly + lh, y + bh) - max(ly, y) >= 0.5 * min(lh, bh) \
                        and x - (lx + lw) <= dp(cfg.emoji_gap_dp):
                    row.append((label, box))
                    break
            else:
                rows.append([(label, box)])
        used: set[int] = set()
        regions: list[BubbleRegion] = []
        for row in rows:
            left = min(b[0] for _, b in row)
            top = min(b[1] for _, b in row)
            right = max(b[0] + b[2] for _, b in row)
            bottom = max(b[1] + b[3] for _, b in row)
            left_gap, right_gap = left, width - right
            if min(left_gap, right_gap) > dp(cfg.emoji_margin_dp) or left_gap == right_gap:
                continue
            direction: Direction = "incoming" if left_gap < right_gap else "outgoing"
            box = (left, top, right - left, bottom - top)
            regions.append(BubbleRegion(
                bbox=box, direction=direction, partial_top=top <= vy + tol,
                partial_bottom=bottom >= vy + vh - tol, attachment=box))
            used.update(label for label, _ in row)
        return used, regions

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
        if cfg.header_solid:
            # Tömör fejléc (M9, WhatsApp): a felső, (majdnem) teljes szélességben
            # fejlécszínű sorok összefüggő sávja. A háttérszínű fejléc szabálya
            # itt hibázna: a fejléc alá érő, levágott buborék sorai
            # „tartalomként” a fejléchez tapadnának.
            full = nonbg[:limit].mean(axis=1) >= cfg.header_solid_frac
            end = int(np.argmin(full)) if not full.all() else limit
            return end if end >= to_px(cfg.header_min_dp) else 0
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
        # Alulról felfelé az első (legalsó) tartalomblokk teteje. Ha a legalsó
        # blokk alacsony, és fölötte magasabb áll, az alsó a telefon navigációs
        # sávja: a beviteli sáv a fölötte lévő (valós felvételen talált hiba,
        # különben a beviteli mező minden képkockán „üzenet” lett).
        runs = _bands(rows, 0)
        if not runs:
            return int(h)
        top, bottom = runs[-1]
        bar = to_px(cfg.system_bar_max_h_dp)
        if len(runs) > 1 and bottom - top < bar and runs[-2][1] - runs[-2][0] >= bar:
            top = runs[-2][0]
        block_top = start + top
        i = top - 1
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
        if bh < to_px(cfg.min_bubble_h_dp):
            # A teljes buborék legkisebb magasságánál alacsonyabb jelöltet csak a
            # nézetablak szélét érintve fogadtuk el: ez szükségképpen levágott
            # darab, az egyenesség-próbától függetlenül (M9 benchmark: egy
            # „farokkal” szélesített, alul levágott szelet nem lett csonkolt, és
            # a rekonstrukcióban magasság-ellentmondás miatt szegmenshatárt okozott).
            partial_top = partial_top or y <= vy + tol
            partial_bottom = partial_bottom or y + bh >= vy + vh - tol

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
            if cfg.wallpaper_open_dp > 0 and bbox[2] < to_px(2.5):
                # Tapétánál a buborék széléhez tapadó mintamaradék keskeny,
                # hamis „sort” adna; ez a lábléc magassági próbáját is elrontotta
                # (M9 benchmark). Valódi sor legalább egy betűnyi (≥ 3,5 dp) széles.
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
        # aljúnál nincs lábléc, ott 2 sor is elég. Ha a lábléc a törzssor végén
        # vagy a buborékon kívül állhat (M9: WhatsApp, Viber), 2 sor is elég.
        needed = 1 if partial_bottom else (
            2 if cfg.footer_inline or cfg.footer_outside else 3)
        # A levágott alsó élhez érő első sor nem címke: csonka, az OCR-je
        # megbízhatatlan, és hamis feladó-ellentmondást okozna (M9 benchmark:
        # „Tag 2” ↔ „Ta sa” miatt szegmenshatár).
        first_cut = bool(lines) and partial_bottom and \
            lines[0][1] + lines[0][3] >= y + bh - to_px(cfg.partial_edge_tol_dp)
        # Tükörkép: felül csonkolt buboréknál, ha a legalsó sor is a levágott
        # felső élig ér, az egyetlen látható sáv csonka (M9 harmadik kör, Viber:
        # egy 16 dp-es szeletből „yu~rr” lett, és meghiúsította az illesztést).
        last_cut = bool(lines) and partial_top and \
            lines[-1][1] <= y + to_px(cfg.partial_edge_tol_dp)
        if first_cut or last_cut:
            # Az egyetlen látható „sor” a levágott élig ér (több összefolyt,
            # csonka sor is lehet): sem címke, sem megbízható törzsszöveg. Szöveg
            # nélküli csonkolt darab marad, a geometria dönt (Signal-regresszió,
            # M9 második kör: a csonka idézet törzsszövegként hamis ütközést adott).
            lines.clear()
            colors.clear()
        if direction == "incoming" and len(lines) >= needed and not partial_top \
                and not first_cut:
            rest = colors[1:-1] if not partial_bottom and len(colors) > 2 else colors[1:]
            others = np.median(np.array(rest), axis=0) if rest else colors[0]
            first = colors[0]
            chroma = float(np.max(first) - np.min(first))
            differs = (float(np.max(np.abs(first - others))) > cfg.sender_color_delta
                       or (len(colors) == 1 and chroma > cfg.sender_color_delta))
            if cfg.footer_inline or cfg.footer_outside:
                # WhatsApp/Viber (M9): a címke színes, a törzs és a lábléc
                # színtelen. A színeltérés önmagában nem elég: a saját sorba tört
                # (szürke) idő mellett a fehér törzssor „eltérő színű” első sor
                # lett, és címkének minősült (M9 vak benchmark).
                differs = differs and chroma > cfg.sender_color_delta
            if differs:
                sender = lines.pop(0)
                colors.pop(0)

        footer: Box | None = None
        # Külső láblécnél (Viber) a buborékon belül nincs lábléc: a jobbra zárt
        # utolsó szót különben tévesen „láblécnek” vennénk.
        if lines and not partial_bottom and not cfg.footer_outside:
            # Viszonyítási magasság: a levágott felső élhez érő (félbevágott)
            # sorok nélkül; ha nincs ép törzssor, a magasságot nem korlátozzuk.
            edge = y + to_px(cfg.partial_edge_tol_dp)
            body = [ln[3] for ln in lines[:-1] if not (partial_top and ln[1] <= edge)]
            max_h = float(max(body)) if body else float('inf')
            last = lines[-1]
            ly0 = last[1] - y
            band = text[ly0:ly0 + last[3]]
            clusters = _bands(band.any(axis=0), to_px(cfg.footer_cluster_gap_dp))
            if cfg.wallpaper_open_dp > 0:
                # A buborék széléhez tapadó tapétamaradék keskeny „csoportja” nem
                # lábléc (M9 benchmark: 2 px-es csík lett „lábléc”, az idő a
                # törzsszövegbe került).
                clusters = [c for c in clusters if c[1] - c[0] >= to_px(2.5)]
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
                        elif cfg.footer_inline:
                            # Soron belüli lábléc (M9, WhatsApp): a törzssor
                            # befoglalója csak a lábléc előtti rész; különben az
                            # idő a törzsszövegbe kerülne.
                            body_part = _bbox_of(band[:, :cx0], x, last[1])
                            if body_part is None:
                                lines.pop()
                            else:
                                lines[-1] = body_part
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

    # --- M9: dátum-pirula és külső lábléc ----------------------------------------

    def _is_date_pill(self, box: Box, width: int, dp: Px) -> bool:
        """Középre igazított, alacsony, mindkét oldalon szabad kitöltött felület-e.

        Args:
            box: A kitöltött komponens befoglalója.
            width: A képszélesség.
            dp: dp → px átváltó.

        Returns:
            Igaz, ha a komponens dátum-pirula (és nem buborék).
        """
        cfg = self.config
        x, _y, bw, bh = box
        left_gap, right_gap = x, width - (x + bw)
        centred = abs((x + bw / 2) - width / 2) <= cfg.date_center_tol_frac * width
        free = min(left_gap, right_gap) >= dp(cfg.min_opposite_gap_dp)
        return centred and free and bh <= dp(cfg.date_max_h_dp)

    def _attach_outside_footer(self, bubble: BubbleRegion, nonbg: Mask, in_bubble: Mask,
                               viewport: Box, dp: Px, width: int) -> BubbleRegion:
        """A buborék MELLETT álló lábléc (Viber) megkeresése és csatolása.

        A Viber az időt (és kimenőnél a kézbesítési jelzést) a buborékon kívül,
        a túloldali szabad sávban, a buborék aljához igazítva mutatja. A
        keresési sáv a buborék alsó ``footer_outside_h_dp`` magasságú része
        mellett van; a buborékhoz legközelebbi szövegcsoport a lábléc, ha
        legfeljebb ``footer_outside_gap_dp`` távolságra kezdődik.

        A forráskapcsolat miatt a buborék befoglalóját a lábléccel bővítjük:
        így a kivágott forráskép az időt is tartalmazza, és az OCR-régió a
        bővített befoglalón belül marad.

        Args:
            bubble: A már elemzett buborék.
            nonbg: Háttértől eltérő pixelek.
            in_bubble: Buborék-komponensek maszkja.
            viewport: A nézetablak.
            dp: dp → px átváltó.
            width: A képszélesség.

        Returns:
            A buborék (lábléccel és bővített befoglalóval, ha a lábléc megvan).
        """
        cfg = self.config
        x, y, bw, bh = bubble.bbox
        vx, vy, vw, vh = viewport
        bottom = y + bh
        y0 = max(vy, bottom - dp(cfg.footer_outside_h_dp))
        y1 = min(vy + vh, bottom + dp(2))
        if bubble.direction == "outgoing":
            x0, x1 = max(0, x - dp(cfg.footer_outside_max_dp)), x
        elif bubble.direction == "incoming":
            x0, x1 = x + bw, min(width, x + bw + dp(cfg.footer_outside_max_dp))
        else:
            return bubble
        if y1 - y0 < dp(4) or x1 - x0 < dp(8):
            return bubble
        # A buborék 2 dp-es környezete kimarad: az élsimított szélső oszlop nem
        # része a (nyitott) komponensnek, és különben ez lenne a „legközelebbi”
        # szövegcsoport (M9 mérés során talált hiba).
        # A dilatáció az ablaknál szélesebb sávon fut, hogy a szomszédos buborék is látszódjon.
        m = dp(2) + 1
        ex0, ex1 = max(0, x0 - m), min(width, x1 + m)
        near_wide = cv2.dilate(in_bubble[y0:y1, ex0:ex1].astype(np.uint8),
                               _kernel(2 * dp(2) + 1)) > 0
        near = near_wide[:, x0 - ex0:x0 - ex0 + (x1 - x0)]
        window = nonbg[y0:y1, x0:x1] & ~near
        # A 2 dp-nél keskenyebb csoport (a buborék élsimított szegélyének
        # maradéka) nem idő (M9 vak benchmark: egy 1 px-es oszlop lett a
        # „legközelebbi” csoport, és az idő hamis dátumelválasztóvá vált).
        clusters = [c for c in _bands(window.any(axis=0), dp(cfg.footer_cluster_gap_dp))
                    if c[1] - c[0] >= dp(2)]
        if not clusters:
            return bubble
        # A buborékhoz legközelebbi csoport: kimenőnél a jobb szélső, bejövőnél
        # a bal szélső; távolsága a buboréktól legfeljebb footer_outside_gap_dp.
        cx0, cx1 = clusters[-1] if bubble.direction == "outgoing" else clusters[0]
        # (A csoporthatárok az ablakhoz relatívak.)
        gap = ((x1 - x0) - cx1) if bubble.direction == "outgoing" else cx0
        if gap > dp(cfg.footer_outside_gap_dp):
            return bubble
        # Az idő a buborék aljához igazodik: a csoport legalsó sorsávja (M9 vak
        # benchmark: a nézetablak tetején, az ablak felső szélén álló más tartalom
        # a befoglalót a szélig nyújtotta, és az idő elveszett).
        column = window[:, cx0:cx1]
        row_bands = _bands(column.any(axis=1), dp(2))
        if not row_bands:
            return bubble
        ry0, ry1 = row_bands[-1]
        box = _bbox_of(column[ry0:ry1], x0 + cx0, y0 + ry0)
        if box is None:
            return bubble
        fx, fy, fw, fh = box
        # A nézetablak szélén levágott idő nem megbízható (csonka számjegyek);
        # a túl alacsony folt (zaj) sem lábléc.
        tol = dp(cfg.partial_edge_tol_dp)
        if fh < dp(4) or fy <= vy + tol or fy + fh >= vy + vh - tol:
            return bubble
        nx0, ny0 = min(x, fx), min(y, fy)
        nx1, ny1 = max(x + bw, fx + fw), max(bottom, fy + fh)
        return _replace(bubble, footer=box, bbox=(nx0, ny0, nx1 - nx0, ny1 - ny0))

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
            if cfg.date_pill and size_ok and float(mask[y:y + h, x:x + w].mean()) < 0.6:
                # Pirulás profilban a dátum tömör pirula; a csupasz szöveg (pl. egy
                # levágott buborék melletti idő) nem dátum (M9 harmadik kör, Viber:
                # „10:17” hamis dátumként elcsúsztatta az illesztést).
                continue
            if centred and not touches_edge and size_ok:
                if cfg.date_pill and w > h:
                    # Pirulánál a régió a pirula BELSEJE (M9 harmadik kör): a
                    # kivágás különben a pirula szélét és a hátteret is tartalmazza,
                    # amit az OCR „(” / „)” jelként olvasott („Nov 21” → „(Ge”).
                    # A szöveg középen áll; vízszintesen a lekerekítés sugarával,
                    # függőlegesen a pirula negyedével szűkítünk.
                    dx, dy = h // 2, h // 4
                    found.append((x + dx, y + vy + dy, w - 2 * dx, h - 2 * dy))
                else:
                    found.append((x, y + vy, w, h))
        return sorted(found, key=lambda b: b[1])


def _replace(bubble: BubbleRegion, **changes: object) -> BubbleRegion:
    """Egy buborék másolata a megadott mezők cseréjével."""
    from dataclasses import replace

    return replace(bubble, **changes)  # type: ignore[arg-type]
