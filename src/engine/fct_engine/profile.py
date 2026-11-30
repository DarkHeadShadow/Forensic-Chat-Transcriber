"""Feldolgozási profilok betöltése (kiválasztás + layout).

Cél:
    Egy profil (pl. ``generic``, ``signal-android``, ``whatsapp-android``,
    ``viber-android``) egy helyen írja le a
    képkocka-kiválasztás küszöbeit és a layout-adaptert annak
    konfigurációjával (plan.md 6.2–6.3: a küszöbök profilban
    konfigurálhatók; a profilválasztás manuálisan felülírható).

Fájlszerkezet:
    ``<profilmappa>/<alkalmazás>/profile.json``, ahol az alkalmazás a
    profilnév első tagja (``signal-android`` → ``profiles/signal/``), a
    plan.md 4. szakaszának mappaszerkezete szerint.

    Kulcsok: ``profile`` (név), ``version``, ``layout_adapter``,
    ``selection`` (lásd ``selection.config``), ``layout`` (adapterfüggő),
    ``ocr`` (lásd ``ocr.config``).

Korlátozások:
    Szigorú betöltés: ismeretlen felső szintű kulcs hiba, hogy elgépelés ne
    maradjon csendben hatástalan.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from fct_engine.errors import InputError
from fct_engine.layout.generic import GenericAdapter
from fct_engine.layout.model import LayoutAdapter
from fct_engine.layout.signal_android import SignalAndroidAdapter, layout_config_from_mapping
from fct_engine.layout.viber_android import ViberAndroidAdapter
from fct_engine.layout.whatsapp_android import WhatsAppAndroidAdapter
from fct_engine.ocr.config import OcrSettings, ocr_settings_from_mapping
from fct_engine.selection.config import SelectionConfig, config_from_mapping, default_profiles_dir
from fct_engine.storage.audit import canonical_json

#: Az elfogadott felső szintű kulcsok.
PROFILE_KEYS = frozenset({"profile", "version", "layout_adapter", "selection", "layout", "ocr"})


@dataclass(frozen=True)
class Profile:
    """Egy betöltött feldolgozási profil.

    Attributes:
        name: A profil neve.
        version: A profilfájl verziója.
        selection: A képkocka-kiválasztás küszöbei.
        adapter: A layout-adapter példány.
        layout_config: A layout szakasz (auditáláshoz és hash-hez).
        ocr: Az OCR-lépés beállításai.
    """

    name: str
    version: str
    selection: SelectionConfig
    adapter: LayoutAdapter
    layout_config: dict[str, object]
    ocr: OcrSettings

    @property
    def layout_sha256(self) -> str:
        """A layout-beállítás (adapter, verziók, konfiguráció) SHA-256 lenyomata."""
        payload = {
            "profile": self.name,
            "profile_version": self.version,
            "adapter": self.adapter.name,
            "adapter_version": self.adapter.version,
            "layout": self.layout_config,
        }
        return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def _valid_name(name: str) -> bool:
    """Csak kisbetű, szám és kötőjel (útvonal-bejárás ellen)."""
    return bool(name) and all(c.islower() or c.isdigit() or c == "-" for c in name)


def profile_path(name: str, profiles_dir: Path | None = None) -> Path:
    """A profilfájl útvonala (``signal-android`` → ``signal/profile.json``).

    Raises:
        InputError: Érvénytelen profilnév.
    """
    if not _valid_name(name):
        raise InputError("profile_name_invalid", "Érvénytelen profilnév.", {"profile": name})
    return (profiles_dir or default_profiles_dir()) / name.split("-")[0] / "profile.json"


def create_adapter(adapter_name: str, layout: object) -> LayoutAdapter:
    """Layout-adapter létrehozása név és konfiguráció alapján.

    Raises:
        InputError: Ismeretlen adapter, vagy a generikushoz megadott konfiguráció.
    """
    if adapter_name == "generic":
        if layout not in (None, {}):
            raise InputError("layout_config_unknown_key",
                             "A generikus adapternek nincs beállítása.")
        return GenericAdapter()
    # A buborékos adapterek: a hiányzó kulcsok az adapter saját alapértékei.
    bubble_adapters: dict[str, type[SignalAndroidAdapter]] = {
        "signal-android": SignalAndroidAdapter,
        "whatsapp-android": WhatsAppAndroidAdapter,
        "viber-android": ViberAndroidAdapter,
    }
    if adapter_name in bubble_adapters:
        cls = bubble_adapters[adapter_name]
        return cls(layout_config_from_mapping(layout or {}, cls.default_config()))
    raise InputError("layout_adapter_unknown", "Ismeretlen layout-adapter.",
                     {"adapter": adapter_name})


def load_profile(name: str, profiles_dir: Path | None = None) -> Profile:
    """Betölt és ellenőriz egy profilt.

    Args:
        name: A profil neve.
        profiles_dir: A profilok gyökere (``None``: alapértelmezett).

    Returns:
        A betöltött profil.

    Raises:
        InputError: Hiányzó/hibás fájl, névütközés, ismeretlen kulcs vagy adapter.
    """
    path = profile_path(name, profiles_dir)
    if not path.is_file():
        raise InputError("profile_not_found", "A profil nem található.", {"path": str(path)})
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InputError("profile_invalid_json", "A profilfájl nem érvényes JSON.") from exc
    if not isinstance(data, dict) or data.get("profile") != name:
        raise InputError("profile_mismatch", "A profilfájl neve nem egyezik.", {"profile": name})
    unknown = sorted(set(data) - PROFILE_KEYS)
    if unknown:
        raise InputError("profile_unknown_key", "Ismeretlen kulcs a profilban.", {"keys": unknown})
    layout = data.get("layout", {})
    adapter = create_adapter(str(data.get("layout_adapter", "generic")), layout)
    return Profile(
        name=name,
        version=str(data.get("version", "0")),
        selection=config_from_mapping(data.get("selection", {})),
        adapter=adapter,
        layout_config=dict(layout) if isinstance(layout, dict) else {},
        ocr=ocr_settings_from_mapping(data.get("ocr")),
    )
