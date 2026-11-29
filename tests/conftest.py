"""Közös pytest fixture-ök az FCT tesztekhez.

Cél:
    Gyakori előfeltételek biztosítása: frissen létrehozott ügy, valódi
    ffmpeg/ffprobe elérhetősége. A segédfüggvények a ``tests_support``
    modulban vannak, hogy a tesztfájlok közvetlenül importálhassák őket.

Korlátozások:
    A valódi FFmpeg-et igénylő fixture-ök hiányzó eszköz esetén *kihagyják*
    a tesztet (pytest skip), amit a futás összegzése külön jelöl – nem
    számít sikernek.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from fct_engine.external_tools import make_locator
from fct_engine.storage.case import CaseHandle, init_case
from tests_support import EXAMINER


@pytest.fixture
def case(tmp_path: Path) -> Iterator[CaseHandle]:
    """Frissen létrehozott, megnyitott ügy ékezetes mappanévvel.

    Yields:
        A megnyitott ügy; a teszt után a kapcsolat lezárul.
    """
    handle = init_case(tmp_path / "ügy ő", examiner=EXAMINER, name="Teszt ügy")
    try:
        yield handle
    finally:
        handle.close()


@pytest.fixture
def ffmpeg() -> str:
    """A valódi ffmpeg útvonala; hiányában a teszt kihagyva (skip)."""
    path = make_locator()("ffmpeg")
    if path is None:
        pytest.skip("ffmpeg nem érhető el – valós integrációs teszt kihagyva")
    return path


@pytest.fixture
def ffprobe() -> str:
    """A valódi ffprobe útvonala; hiányában a teszt kihagyva (skip)."""
    path = make_locator()("ffprobe")
    if path is None:
        pytest.skip("ffprobe nem érhető el – valós integrációs teszt kihagyva")
    return path
