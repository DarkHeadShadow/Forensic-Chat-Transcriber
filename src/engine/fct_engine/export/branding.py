"""Arculati elemek az exporthoz (docs/BRANDING.md, B7).

Cél:
    A HTML riport fejlécébe a **jóváhagyott** FCT logó kerül, beágyazva (data
    URI), külső hivatkozás nélkül (FCT-arculati-integracio.md 4. és 7. pont).

Integritás:
    A logót a jóváhagyott csomag SHA-256 jegyzéke (``assets/SHA256SUMS``)
    szerint ellenőrizzük beágyazás előtt: módosított vagy ismeretlen fájl nem
    kerülhet a riportba (az eredeti grafikai fájlok nem módosíthatók).

Helykeresés:
    ``FCT_ASSETS_DIR`` környezeti változó, ennek hiányában forrásból futtatva a
    repository ``assets/`` mappája (a telepítőcsomag az M8 feladata).

Színpaletta:
    A jóváhagyott paletta (docs/BRANDING.md); a státuszszín mellett mindig
    szöveges címke is szerepel (a státusz soha nem csak színnel jelölt).
"""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path

from fct_engine.errors import ProcessingError

#: Környezeti változó az arculati mappa felülírására.
ASSETS_ENV = "FCT_ASSETS_DIR"

#: A riportfejléc logója (600 px széles változat: éles, de kis méretű).
REPORT_LOGO = "logos/FCT-logo-600.png"

#: Jóváhagyott színpaletta (docs/BRANDING.md).
PALETTE = {
    "background": "#031426",
    "panel": "#082B4D",
    "accent": "#0078D4",
    "highlight": "#00D9FF",
    "secondary": "#B8E8FF",
    "text": "#F2F7FC",
    "verified": "#22C55E",
    "needs_review": "#F59E0B",
    "error": "#EF4444",
}


def default_assets_dir() -> Path:
    """Az arculati mappa útvonala (létezése nem garantált)."""
    override = os.environ.get(ASSETS_ENV)
    if override:
        return Path(override)
    # src/engine/fct_engine/export/branding.py → a repository gyökere 4 szinttel feljebb.
    return Path(__file__).resolve().parents[4] / "assets"


def _approved_hashes(assets_dir: Path) -> dict[str, str]:
    """A ``SHA256SUMS`` jegyzék beolvasása (relatív útvonal → hash)."""
    sums = assets_dir / "SHA256SUMS"
    if not sums.is_file():
        raise ProcessingError("branding_manifest_missing",
                              "Hiányzik az arculati csomag hash-jegyzéke.", {"path": str(sums)})
    result: dict[str, str] = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) == 2:
            result[parts[1].lstrip("*").removeprefix("./")] = parts[0].lower()
    return result


def logo_data_uri(assets_dir: Path | None = None) -> str:
    """A jóváhagyott logó data URI-ként, hash-ellenőrzés után.

    Args:
        assets_dir: Az arculati mappa; ``None`` esetén :func:`default_assets_dir`.

    Returns:
        ``data:image/png;base64,...`` alakú szöveg.

    Raises:
        ProcessingError: Hiányzó logó vagy jegyzék, illetve a jóváhagyottól
            eltérő tartalom (``branding_asset_modified``).
    """
    root = assets_dir or default_assets_dir()
    path = root / REPORT_LOGO
    if not path.is_file():
        raise ProcessingError("branding_asset_missing", "Hiányzik a jóváhagyott logó.",
                              {"path": str(path)})
    data = path.read_bytes()
    expected = _approved_hashes(root).get(REPORT_LOGO)
    if expected is None or hashlib.sha256(data).hexdigest() != expected:
        raise ProcessingError("branding_asset_modified",
                              "A logó nem egyezik a jóváhagyott arculati csomaggal.",
                              {"path": str(path)})
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")
