"""Külső programok (FFmpeg, ffprobe, Tesseract) megkeresése.

Cél:
    Egyetlen, determinisztikus keresési szabály a ``doctor`` és a
    feldolgozó modulok számára, hogy mindkettő ugyanazt a binárist használja.

Bemenet:
    ``FCT_<NÉV>`` környezeti változók, PATH, ismert Windows telepítési helyek.

Kimenet:
    A futtatható állomány útvonala vagy ``None``.

Korlátozások:
    Csak keres, nem futtat semmit. A futtatás mindig a hívó felelőssége,
    shell nélkül és időkorláttal.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

#: Windows alapértelmezett telepítési helyek PATH-on kívüli programokhoz.
#: A Tesseract UB-Mannheim telepítője alapból nem veszi fel magát a PATH-ra,
#: ezért ezt a helyet is megnézzük. Ez csak felderítés: a jelentések mindig
#: kiírják a ténylegesen használt útvonalat.
WINDOWS_FALLBACK_PATHS: Mapping[str, tuple[str, ...]] = {
    "tesseract": (r"C:\Program Files\Tesseract-OCR\tesseract.exe",),
    "ffmpeg": (),
    "ffprobe": (),
}

#: Típusálnév: egy programot megkereső függvény (név -> útvonal vagy None).
Locator = Callable[[str], "str | None"]


def make_locator(
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    is_file: Callable[[str], bool] = lambda p: Path(p).is_file(),
    fallbacks: Mapping[str, tuple[str, ...]] = WINDOWS_FALLBACK_PATHS,
) -> Locator:
    """Létrehoz egy programkereső függvényt rögzített keresési sorrenddel.

    Keresési sorrend (az első találat nyer):
        1. ``FCT_<NÉV>`` környezeti változó – a felhasználó explicit választása
           elsőbbséget élvez, hogy reprodukálható legyen, melyik bináris fut.
        2. ``PATH`` (``shutil.which``).
        3. Ismert Windows telepítési helyek (:data:`WINDOWS_FALLBACK_PATHS`).

    Args:
        env: Környezeti változók; ``None`` esetén ``os.environ``.
        which: PATH-kereső függvény (tesztekben helyettesíthető).
        is_file: Fájllétezés-ellenőrző (tesztekben helyettesíthető).
        fallbacks: Programnév -> tartalék útvonalak leképezése.

    Returns:
        Függvény, amely a programnévhez az útvonalat vagy ``None``-t adja.
    """
    environment = os.environ if env is None else env

    def locate(name: str) -> str | None:
        """Megkeresi a megadott nevű programot a fenti sorrendben."""
        override = environment.get(f"FCT_{name.upper()}")
        if override:
            # Explicit beállítás esetén nem esünk vissza csendben a PATH-ra:
            # ha a megadott útvonal rossz, azt hiányként kell látni.
            return override if is_file(override) else None
        on_path = which(name)
        if on_path:
            return on_path
        for candidate in fallbacks.get(name, ()):
            if is_file(candidate):
                return candidate
        return None

    return locate
