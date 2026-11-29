"""A jóváhagyott FCT arculati fájlok változatlanságának ellenőrzése.

Ellenőrzött követelmény:
    FCT-arculati-integracio.md 6. pont: „Az eredeti grafikai fájlokat ne
    módosítsd.” Az ``assets/SHA256SUMS`` a csomag kicsomagolásakor (M0)
    rögzített hash-eket tartalmazza; bármely bájt módosulása ezt a tesztet
    elbuktatja.

Előfeltételek:
    Az ``assets/`` mappa és a ``SHA256SUMS`` jegyzék a repository gyökerében.

Várt eredmény:
    Minden felsorolt fájl létezik és SHA-256 hash-e egyezik; a jegyzékben
    szerepel a hivatalos ikon (``FCT.ico``) és logó (``FCT-logo.png``).
"""

from __future__ import annotations

import hashlib
import unittest
from pathlib import Path

#: Az arculati fájlok gyökere.
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

#: Olvasási blokkméret bájtban: streaming hash, hogy nagy fájl se kerüljön
#: egészben memóriába (ugyanaz az elv, mint a bizonyítékok hash-elésénél).
CHUNK_SIZE = 1024 * 1024


def sha256_of(path: Path) -> str:
    """Kiszámítja egy fájl SHA-256 hash-ét blokkonkénti olvasással.

    Args:
        path: A hash-elendő fájl.

    Returns:
        A hash kisbetűs hexadecimális alakja.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest() -> dict[str, str]:
    """Beolvassa a ``sha256sum`` formátumú jegyzéket.

    Formátum soronként: ``<hash> *./relatív/útvonal`` (bináris mód jelölővel).

    Returns:
        Relatív útvonal (``/`` elválasztóval, ``./`` nélkül) -> várt hash.
    """
    entries: dict[str, str] = {}
    for line in (ASSETS_DIR / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, name = line.split(maxsplit=1)
        # A '*' a sha256sum bináris mód jelölője, a './' a find kimenetéből ered.
        entries[name.lstrip("*").removeprefix("./")] = digest.lower()
    return entries


class AssetIntegrityTest(unittest.TestCase):
    """Az arculati csomag fájljai bájtra azonosak a jóváhagyott eredetivel."""

    def test_manifest_lists_official_icon_and_logo(self) -> None:
        """A jegyzék tartalmazza a hivatalos ikont és logót."""
        manifest = read_manifest()
        self.assertIn("icons/FCT.ico", manifest)
        self.assertIn("logos/FCT-logo.png", manifest)

    def test_all_assets_unchanged(self) -> None:
        """Minden jegyzékben szereplő fájl létezik, és a hash-e egyezik."""
        for relative, expected in read_manifest().items():
            with self.subTest(file=relative):
                path = ASSETS_DIR / relative
                self.assertTrue(path.is_file(), f"Hiányzó arculati fájl: {relative}")
                self.assertEqual(sha256_of(path), expected, f"Módosult fájl: {relative}")


if __name__ == "__main__":
    unittest.main()
