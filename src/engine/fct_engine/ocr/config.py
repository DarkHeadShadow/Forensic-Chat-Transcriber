"""Az OCR-lépés profilból betölthető beállításai.

Cél:
    A plan.md 14. szakasza: a PSM-beállításokat (és az OCR egyéb
    paramétereit) profilban kell rögzíteni; az OCR-motor választása
    felhasználói beállítás; a modellek lenyomata rögzíthető.

Mezők: lásd :class:`OcrSettings` és ``profiles/*/README.md``.

Korlátozások:
    Szigorú betöltés: ismeretlen kulcs, rossz típus vagy tartomány hiba.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field

from fct_engine.errors import InputError
from fct_engine.ocr.preprocess import VARIANTS
from fct_engine.ocr.tesseract import LANG_RE
from fct_engine.storage.audit import canonical_json

#: Az ismert régiófajták (a ``layout_regions`` szerint).
REGION_KINDS = ("body", "sender", "footer", "quote")

#: Támogatott hagyományos OCR-motorok (a generatív AI nem része az M4-nek).
ENGINES = ("tesseract", "paddleocr")


@dataclass(frozen=True)
class OcrSettings:
    """Az OCR-lépés beállításai.

    Attributes:
        engine: A motor neve.
        languages: Nyelvkódok ``+``-szal (pl. ``"hun+eng"``).
        variants: A régiónként futtatott előfeldolgozási változatok. Több
            változatnál a legnagyobb átlagos bizonyosságú nyer; ez üres
            régiónál a kitalált szöveget részesítheti előnyben (lásd docs/OCR.md).
        psm: Régiófajta → Tesseract oldalszegmentálási mód (6 = blokk, 7 = sor).
        oem: Tesseract motor-mód (1 = LSTM).
        min_confidence: Ez alatti átlagos bizonyosságnál ``low_confidence`` jelzés.
        uncertain_word_confidence: Ez alatti szóbizonyosságnál a szó bizonytalan.
        region_margin_px: A régió köré (a buborékon belül) vett kontextusmargó.
        workers: Párhuzamos OCR-folyamatok száma (plan.md 3.: induló érték 2).
        queue_size: Egyszerre feldolgozásra adott régiók felső száma (32).
        model_sha256: Motorfüggő modell-lenyomatok (Tesseractnál nyelvkód,
            PaddleOCR-nál ``det``/``rec`` szerep; üresen nincs rögzítés).
    """

    engine: str = "tesseract"
    languages: str = "hun+eng"
    # Benchmark (M4, 1800 minta): a gray_norm a legjobb (CER 0,40%, ékezet
    # 6015/6030, kitalálás 0/180); a 2× nagyítás ront (0,70%), és csak-emoji
    # buborékra 5/90 esetben szöveget talál ki. Mivel az üres eredménynek nincs
    # bizonyossága, több változatnál a kitalált szöveg nyerné a kiválasztást.
    variants: tuple[str, ...] = ("gray_norm",)
    psm: dict[str, int] = field(
        default_factory=lambda: {"body": 6, "sender": 7, "footer": 7, "quote": 6})
    oem: int = 1
    min_confidence: float = 60.0
    uncertain_word_confidence: float = 50.0
    region_margin_px: int = 4
    workers: int = 2
    queue_size: int = 32
    model_sha256: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Tartomány- és érvényesség-ellenőrzés.

        Raises:
            InputError: Érvénytelen érték esetén.
        """
        bad: list[str] = []
        if self.engine not in ENGINES:
            bad.append("engine")
        if not LANG_RE.match(self.languages):
            bad.append("languages")
        if not self.variants or any(v not in VARIANTS for v in self.variants):
            bad.append("variants")
        if set(self.psm) != set(REGION_KINDS) or any(
                not isinstance(v, int) or not 0 <= v <= 13 for v in self.psm.values()):
            bad.append("psm")
        if self.oem not in (0, 1, 2, 3):
            bad.append("oem")
        if not 0 <= self.min_confidence <= 100 or not 0 <= self.uncertain_word_confidence <= 100:
            bad.append("confidence")
        if self.region_margin_px < 0 or not 1 <= self.workers <= 16 or self.queue_size < 1:
            bad.append("region_margin_px / workers / queue_size")
        invalid_pin_keys = (
            {key for key in self.model_sha256
             if not LANG_RE.fullmatch(key) or "+" in key}
            if self.engine == "tesseract"
            else set(self.model_sha256) - {"det", "rec"}
        )
        if (invalid_pin_keys
                or any(not isinstance(v, str) or len(v) != 64
                       or any(c not in "0123456789abcdef" for c in v.lower())
                       for v in self.model_sha256.values())):
            bad.append("model_sha256")
        if bad:
            raise InputError("ocr_config_invalid", "Érvénytelen OCR-beállítás.", {"fields": bad})

    def to_dict(self) -> dict[str, object]:
        """Szótár (audit, hash)."""
        data = asdict(self)
        data["variants"] = list(self.variants)
        return data

    @property
    def sha256(self) -> str:
        """A beállítás kanonikus lenyomata."""
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()

    def with_languages(self, languages: str) -> OcrSettings:
        """Másolat más nyelvkóddal (CLI ``--lang`` felülírás)."""
        data = self.to_dict()
        data["languages"] = languages
        data["variants"] = tuple(self.variants)
        return OcrSettings(**data)  # type: ignore[arg-type]


def ocr_settings_from_mapping(data: object) -> OcrSettings:
    """Profil ``ocr`` szakaszából beállítás (szigorúan).

    Raises:
        InputError: Nem objektum, ismeretlen kulcs, rossz típus.
    """
    if data is None:
        return OcrSettings()
    if not isinstance(data, dict):
        raise InputError("ocr_config_invalid", "Az ocr szakasz nem objektum.")
    known = set(OcrSettings.__dataclass_fields__)
    unknown = sorted(set(data) - known)
    if unknown:
        raise InputError("ocr_config_unknown_key", "Ismeretlen OCR-kulcs.", {"keys": unknown})
    values = dict(data)
    if "variants" in values:
        if not isinstance(values["variants"], list):
            raise InputError("ocr_config_type", "A variants lista kell legyen.")
        values["variants"] = tuple(values["variants"])
    for key in ("psm", "model_sha256"):
        if key in values and not isinstance(values[key], dict):
            raise InputError("ocr_config_type", "Objektum szükséges.", {"key": key})
    try:
        return OcrSettings(**values)
    except TypeError as exc:
        raise InputError("ocr_config_type", "Érvénytelen OCR-beállítás típus.") from exc
