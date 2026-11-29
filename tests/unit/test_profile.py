"""A feldolgozási profilok betöltésének egységtesztjei.

Ellenőrzött követelmények (plan.md 6.2–6.3): a küszöbök profilban
konfigurálhatók, a profilválasztás manuális; a szállított profilfájlok és a
kódbeli alapértékek nem térhetnek el; a betöltés szigorú.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from fct_engine.errors import InputError
from fct_engine.layout.signal_android import SignalAndroidAdapter, SignalLayoutConfig
from fct_engine.profile import load_profile, profile_path
from fct_engine.selection.config import SelectionConfig


def test_signal_profile_matches_code_defaults() -> None:
    """A ``signal-android`` profil a kódbeli alapértékekkel azonos.

    A layout-szakasz pontosan az alapérték; a kiválasztás az alapérték, plusz
    a Signal fejléc / beviteli sáv kizárása (ROI).
    """
    profile = load_profile("signal-android")
    assert isinstance(profile.adapter, SignalAndroidAdapter)
    assert profile.adapter.config == SignalLayoutConfig()
    assert profile.selection == replace(SelectionConfig(), roi_top_frac=0.125,
                                        roi_bottom_frac=0.1)


def test_profile_directory_mapping() -> None:
    """``signal-android`` → ``profiles/signal/`` (plan.md 4. mappaszerkezet)."""
    assert profile_path("signal-android").parent.name == "signal"
    assert profile_path("generic").parent.name == "generic"


def test_layout_hash_depends_on_config(tmp_path: Path) -> None:
    """Más layout-beállítás más lenyomatot ad (idempotencia-kulcs)."""
    base = load_profile("signal-android")
    data = json.loads(profile_path("signal-android").read_text(encoding="utf-8"))
    data["layout"]["bg_delta"] = 15
    (tmp_path / "signal").mkdir()
    (tmp_path / "signal" / "profile.json").write_text(json.dumps(data), encoding="utf-8")
    changed = load_profile("signal-android", tmp_path)
    assert changed.layout_sha256 != base.layout_sha256


@pytest.mark.parametrize(
    ("patch", "code"),
    [({"extra": 1}, "profile_unknown_key"),
     ({"layout_adapter": "whatsapp"}, "layout_adapter_unknown"),
     ({"layout_adapter": "generic", "layout": {"bg_delta": 1}}, "layout_config_unknown_key")],
)
def test_profile_strictness(tmp_path: Path, patch: dict[str, object], code: str) -> None:
    """Ismeretlen kulcs, ismeretlen adapter, generikushoz adott beállítás → hiba."""
    data = json.loads(profile_path("signal-android").read_text(encoding="utf-8"))
    data.update(patch)
    (tmp_path / "signal").mkdir()
    (tmp_path / "signal" / "profile.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InputError) as info:
        load_profile("signal-android", tmp_path)
    assert info.value.code == code
