"""A képkocka-kiválasztás konfigurációja (profilból betölthető küszöbök).

Cél:
    A plan.md 6.2 szakasza szerint a kiválasztási küszöbök profilban
    konfigurálhatók, benchmarkkal kalibrálandók, és nem végleges konstansok.
    Ez a modul a küszöbök típusos, ellenőrzött tárolója.

Felelősség:
    - Alapértékek (a ``generic`` profil kiindulópontja).
    - JSON profil betöltése szigorú kulcsellenőrzéssel: ismeretlen kulcs
      hiba, hogy egy elgépelt küszöbnév ne maradjon csendben hatástalan.
    - Kanonikus SHA-256 ellenőrzőösszeg a konfigurációról; ez a feladat
      idempotencia-kulcsának része (plan.md 6.6), és bekerül az auditba.

Korlátozások:
    A számértékek M2-ben szintetikus tesztvideókon kalibráltak; valós
    felvételeken (M8 benchmark) újrahangolandók. A metrikák a 0–1 skálára
    normalizált szürkeárnyalatos különbségek (lásd ``metrics.py``).
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from fct_engine.errors import InputError
from fct_engine.storage.audit import canonical_json

#: A profilmappa helyét felülíró környezeti változó (telepített csomagban
#: vagy egyedi profilkészletnél).
PROFILES_ENV = "FCT_PROFILES_DIR"


@dataclass(frozen=True)
class SelectionConfig:
    """A képkocka-kiválasztás küszöbértékei.

    Attributes:
        thumb_width: Az összehasonlító bélyegkép szélessége pixelben. Kicsi,
            hogy minden dekódolt képkocka olcsón előszűrhető legyen.
        sharpness_width: Az élességméréshez használt legnagyobb szélesség.
            Egységes méretre hozzuk, hogy a küszöb felbontásfüggetlen legyen.
        min_sharpness: A Laplace-variancia alsó határa; alatta a képkocka
            túl homályos az OCR-hez, ezért nem választható.
        motion_threshold: Az előző képkockához mért átlagos különbség
            (0–1); mozgáshoz ennél nagyobb különbség kell.
        min_shift_px: A mozgáshoz szükséges legkisebb, hitelesen mért
            elmozdulás bélyegkép-pixelben. Elmozdulás nélküli változás
            (helyi animáció) tartalomváltozás, nem görgetés.
        cut_threshold: Ekkora hirtelen különbség és megbízható eltolás
            hiánya folytonossági szakadást jelez (vágás vagy túl gyors görgetés).
        cut_hist_correlation: Szakadásnál a két kép világosság-hisztogramjának
            korrelációja; ez alatt eltérő megjelenés → valódi vágás (nincs gap),
            felette hasonló felület → túl gyors görgetés (gap).
        target_overlap: Görgetés közben akkor választunk új képkockát, ha az
            utoljára kiválasztottal közös rész ennyire (vagy jobban) lecsökkent.
            0,5: az egymást követő kiválasztott képkockák kb. félig fedik egymást.
        min_overlap: Ennél kisebb átfedés két egymást követő kiválasztott
            képkocka között lefedettségi hiányt (gap) jelent.
        max_residual: Az eltolással illesztett bélyegképek maradék különbsége
            (0–1); ha nagyobb, az eltolásbecslés nem megbízható (átfedés = 0).
        content_change_threshold: Nyugalmi állapotban ennyi (teljes képre
            átlagolt) változás az utolsó kiválasztotthoz képest új információt
            jelent (pl. új üzenet).
        local_cell: A helyi változásmérés cellamérete bélyegkép-pixelben.
        local_change_threshold: A legjobban megváltozott cella átlagos
            különbsége (0–1), amely fölött helyi új információt feltételezünk
            (reakció, időbélyeg, kézbesítési jelzés). Mérés (M2, x264):
            tömörítési zaj ≤ 0,0054; időbélyeg ≈ 0,077; reakció ≈ 0,21.
        settle_min_change: Görgetés megállásakor ennél nagyobb változás esetén
            a megállt (éles) képkockát kiválasztjuk.
        static_min_interval_ms: Nyugalmi állapotban két kiválasztás között
            legalább ennyi idő telik el (500 ms = legfeljebb 2 kép/s,
            plan.md 6.2).
        roi_top_frac: A vizsgálati sáv (ROI) felett kihagyott rész aránya. A
            nem görgő fejléc nélkül az átfedés a görgő területhez mérhető
            (plan.md 6.2: előszűrés kicsinyített ROI-n). Generikus: 0.
        roi_bottom_frac: A vizsgálati sáv alatt kihagyott rész aránya (pl.
            beviteli sáv). Generikus: 0.
        truncation_tolerance_ms: Ha az utolsó dekódolt képkocka ennél
            korábban van a konténerben megadott végnél, a streamet csonkoltnak
            tekintjük (gap).
        motion_flatten_delta: Háttérkisimítás az eltolásbecslés előtt,
            szürkeárnyalat-egységben (M9). A bélyegkép leggyakoribb (háttér-)
            értékéhez ennél közelebbi pixelek a háttérértéket kapják. A nem
            görgő, halvány mintázatú háttér (WhatsApp „doodle” tapéta) a
            fázis-korrelációban különben erős „nulla eltolás” jelet ad, és ha
            kevés buborék látszik, ez győz: a görgetés észrevétlen marad (M9
            mérés). A kisimítás a halvány mintát eltünteti, a szöveg erős
            kontrasztja megmarad. 0 = kikapcsolva; ilyenkor a kulcs a
            lenyomatba sem kerül (a korábbi profilok lenyomata változatlan).
    """

    thumb_width: int = 160
    sharpness_width: int = 720
    min_sharpness: float = 60.0
    motion_threshold: float = 0.004
    min_shift_px: float = 0.25
    cut_threshold: float = 0.12
    cut_hist_correlation: float = 0.8
    target_overlap: float = 0.5
    min_overlap: float = 0.15
    max_residual: float = 0.05
    content_change_threshold: float = 0.01
    local_cell: int = 8
    local_change_threshold: float = 0.02
    settle_min_change: float = 0.002
    static_min_interval_ms: int = 500
    truncation_tolerance_ms: int = 500
    roi_top_frac: float = 0.0
    roi_bottom_frac: float = 0.0
    motion_flatten_delta: float = 0.0

    def __post_init__(self) -> None:
        """Ellenőrzi az értékek értelmes tartományát.

        Raises:
            InputError: Tartományon kívüli vagy ellentmondásos érték esetén.
        """
        problems: list[str] = []
        if self.thumb_width < 16 or self.sharpness_width < self.thumb_width:
            problems.append("thumb_width / sharpness_width")
        for name in ("motion_threshold", "cut_threshold", "max_residual",
                     "content_change_threshold", "settle_min_change",
                     "local_change_threshold"):
            if not 0.0 <= float(getattr(self, name)) <= 1.0:
                problems.append(name)
        # A gap-küszöbnek a célátfedés alatt kell lennie, különben minden
        # szabályos görgetési kiválasztás hiánynak minősülne.
        if not 0.0 <= self.min_overlap < self.target_overlap <= 1.0:
            problems.append("min_overlap < target_overlap")
        if not -1.0 <= self.cut_hist_correlation <= 1.0:
            problems.append("cut_hist_correlation")
        if not (0.0 <= self.roi_top_frac and 0.0 <= self.roi_bottom_frac
                and self.roi_top_frac + self.roi_bottom_frac <= 0.6):
            problems.append("roi_top_frac / roi_bottom_frac")
        if self.min_shift_px < 0:
            problems.append("min_shift_px")
        if not 2 <= self.local_cell <= self.thumb_width:
            problems.append("local_cell")
        if self.min_sharpness < 0 or self.static_min_interval_ms < 0:
            problems.append("min_sharpness / static_min_interval_ms")
        if self.truncation_tolerance_ms < 0:
            problems.append("truncation_tolerance_ms")
        if not 0.0 <= self.motion_flatten_delta <= 128.0:
            problems.append("motion_flatten_delta")
        if problems:
            raise InputError(
                "selection_config_invalid",
                "Érvénytelen kiválasztási konfiguráció.",
                {"fields": problems},
            )

    def to_dict(self) -> dict[str, object]:
        """A konfiguráció szótárként (audithoz, hash-hez).

        A kikapcsolt (0) ``motion_flatten_delta`` kimarad, így az M9 előtti
        profilok (Signal, generikus) lenyomata és idempotencia-kulcsa nem változik.
        """
        data = asdict(self)
        if not self.motion_flatten_delta:
            del data["motion_flatten_delta"]
        return data

    @property
    def sha256(self) -> str:
        """A konfiguráció kanonikus JSON-jának SHA-256 lenyomata."""
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()


def config_from_mapping(data: object) -> SelectionConfig:
    """Szótárból (pl. JSON ``selection`` szakasz) konfigurációt készít.

    Args:
        data: JSON objektum; a hiányzó kulcsok az alapértéket kapják.

    Returns:
        Az ellenőrzött konfiguráció.

    Raises:
        InputError: Nem objektum, ismeretlen kulcs vagy rossz típus esetén.
    """
    if not isinstance(data, dict):
        raise InputError("selection_config_invalid", "A kiválasztási szakasz nem objektum.")
    known = {f.name: f for f in fields(SelectionConfig)}
    unknown = sorted(set(data) - set(known))
    if unknown:
        raise InputError(
            "selection_config_unknown_key",
            "Ismeretlen kulcs a kiválasztási konfigurációban.",
            {"keys": unknown},
        )
    values: dict[str, int | float] = {}
    for key, raw in data.items():
        expected = known[key].type
        # A bool az int alosztálya; kifejezetten kizárjuk, hogy a 'true'
        # ne válhasson csendben 1-es küszöbbé.
        if isinstance(raw, bool) or not isinstance(raw, int | float):
            raise InputError("selection_config_type", "Nem szám érték.", {"key": key})
        if expected == "int" and not isinstance(raw, int):
            raise InputError("selection_config_type", "Egész szám szükséges.", {"key": key})
        values[key] = raw
    return SelectionConfig(**values)  # type: ignore[arg-type]


def default_profiles_dir() -> Path:
    """Megadja a profilok gyökérmappáját.

    Sorrend: ``FCT_PROFILES_DIR`` környezeti változó, majd forrásból futtatva
    a repository ``profiles/`` mappája.

    Returns:
        A profilmappa útvonala (létezése nem garantált).
    """
    override = os.environ.get(PROFILES_ENV)
    if override:
        return Path(override)
    # src/engine/fct_engine/selection/config.py → a repository gyökere 4 szinttel feljebb.
    return Path(__file__).resolve().parents[4] / "profiles"


def load_profile_selection(name: str, profiles_dir: Path | None = None) -> SelectionConfig:
    """Betölti egy profil kiválasztási konfigurációját.

    A teljes profil (layout-adapterrel együtt) betöltése a
    :func:`fct_engine.profile.load_profile` feladata; ez a függvény annak
    kiválasztási szakaszát adja vissza.

    Args:
        name: A profil neve (pl. ``"generic"``).
        profiles_dir: A profilok gyökere; ``None`` esetén :func:`default_profiles_dir`.

    Returns:
        Az ellenőrzött konfiguráció.

    Raises:
        InputError: Érvénytelen név, hiányzó vagy hibás profilfájl.
    """
    # Helyi import: a profile modul ezt a modult importálja (körkörösség elkerülése).
    from fct_engine.profile import load_profile

    return load_profile(name, profiles_dir).selection
