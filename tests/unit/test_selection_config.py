"""A kiválasztási konfiguráció és a profilbetöltés egységtesztjei.

Ellenőrzött követelmények (plan.md 6.2): a küszöbök profilban
konfigurálhatók; a betöltés szigorú (elgépelt kulcs nem marad csendben
hatástalan); a konfiguráció hash-e stabil, és változáskor eltér
(idempotencia-kulcs, plan.md 6.6).
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from fct_engine.errors import InputError
from fct_engine.selection.config import (
    SelectionConfig,
    config_from_mapping,
    default_profiles_dir,
    load_profile_selection,
)


def test_generic_profile_matches_code_defaults() -> None:
    """A szállított ``generic`` profil pontosan a kódbeli alapértékeket tartalmazza.

    Így a dokumentált profil és a beépített alapérték nem térhet el egymástól.
    """
    assert load_profile_selection("generic") == SelectionConfig()
    assert (default_profiles_dir() / "generic" / "README.md").is_file()


def test_hash_stable_and_sensitive() -> None:
    """Azonos konfiguráció azonos hash-t ad, egy küszöb módosítása eltérőt."""
    base = SelectionConfig()
    assert base.sha256 == SelectionConfig().sha256
    assert base.sha256 != replace(base, min_sharpness=61.0).sha256


@pytest.mark.parametrize(
    ("data", "code"),
    [
        ({"min_sharpnes": 1.0}, "selection_config_unknown_key"),  # elgépelés
        ({"min_sharpness": True}, "selection_config_type"),  # bool nem szám
        ({"thumb_width": 160.5}, "selection_config_type"),  # egész kell
        ({"min_overlap": 0.6, "target_overlap": 0.5}, "selection_config_invalid"),
        ({"motion_threshold": 1.5}, "selection_config_invalid"),
        ([], "selection_config_invalid"),
    ],
)
def test_invalid_config_rejected(data: object, code: str) -> None:
    """Érvénytelen konfiguráció stabil hibakóddal elutasítva."""
    with pytest.raises(InputError) as info:
        config_from_mapping(data)
    assert info.value.code == code


@pytest.mark.parametrize("name", ["../generic", "Generic", "", "a/b"])
def test_profile_name_validation(name: str) -> None:
    """Útvonal-bejárásra alkalmas vagy szabálytalan profilnév elutasítva."""
    with pytest.raises(InputError) as info:
        load_profile_selection(name)
    assert info.value.code == "profile_name_invalid"


def test_profile_mismatch_and_missing(tmp_path: Path) -> None:
    """Hiányzó profil, illetve névben eltérő profilfájl hibát ad."""
    with pytest.raises(InputError) as missing:
        load_profile_selection("nincs-ilyen", tmp_path)
    assert missing.value.code == "profile_not_found"
    (tmp_path / "proba").mkdir()
    (tmp_path / "proba" / "profile.json").write_text(
        json.dumps({"profile": "mas", "selection": {}}), encoding="utf-8"
    )
    with pytest.raises(InputError) as mismatch:
        load_profile_selection("proba", tmp_path)
    assert mismatch.value.code == "profile_mismatch"
