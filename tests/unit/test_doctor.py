"""A ``doctor`` környezetfelmérő egységtesztjei, valódi külső programok nélkül.

Ellenőrzött követelmények:
    - plan.md 9. szakasz, M0 és 14. szakasz: Tesseract ``hun``/``eng`` nyelvi
      adatok, FFmpeg/ffprobe megléte ellenőrzött és jelentett.
    - A keresési sorrend determinisztikus (env változó > PATH > tartalék út).
    - Hibás explicit beállítás nem esik vissza csendben más binárisra.

Előfeltételek:
    Nincs; a programkeresés és -futtatás dependency injectionnel helyettesített.
"""

from __future__ import annotations

import unittest
from collections.abc import Sequence

from fct_engine.cli import doctor

#: Valósághű ``tesseract --list-langs`` kimenet (a fejlesztői gépen mért formátum).
LANGS_OUTPUT_ENG_ONLY = (
    'List of available languages in "C:/Tesseract-OCR/tessdata/" (2):\neng\nosd\n'
)


def fake_runner(outputs: dict[str, str]) -> doctor.ProbeRunner:
    """Hamis parancsfuttatót ad vissza, amely a második argumentum szerint válaszol.

    Args:
        outputs: Argumentum (pl. ``"--list-langs"``) -> visszaadott kimenet.

    Returns:
        A :data:`doctor.ProbeRunner` szerződésnek megfelelő függvény.
    """

    def run(command: Sequence[str]) -> str | None:
        """Visszaadja az előre rögzített kimenetet, ismeretlen parancsra ``None``-t."""
        return outputs.get(command[1]) if len(command) > 1 else None

    return run


class ParseLanguagesTest(unittest.TestCase):
    """A ``--list-langs`` kimenet feldolgozása."""

    def test_header_is_skipped(self) -> None:
        """A fejlécsor nem kerül a nyelvek közé."""
        self.assertEqual(doctor.parse_tesseract_languages(LANGS_OUTPUT_ENG_ONLY), ("eng", "osd"))

    def test_empty_and_none(self) -> None:
        """Üres vagy hiányzó kimenetből üres nyelvlista lesz, nem kivétel."""
        self.assertEqual(doctor.parse_tesseract_languages(None), ())
        self.assertEqual(doctor.parse_tesseract_languages(""), ())

    def test_noise_lines_ignored(self) -> None:
        """Szóközt tartalmazó (figyelmeztető) sor nem válhat hamis nyelvkóddá."""
        output = "Warning: something odd\nhun\neng\n"
        self.assertEqual(doctor.parse_tesseract_languages(output), ("eng", "hun"))


class LocatorTest(unittest.TestCase):
    """A programkeresési sorrend."""

    def test_env_override_wins(self) -> None:
        """Az ``FCT_TESSERACT`` beállítás elsőbbséget élvez a PATH-szal szemben."""
        locate = doctor.make_locator(
            env={"FCT_TESSERACT": r"D:\tools\tesseract.exe"},
            which=lambda _n: r"C:\path\tesseract.exe",
            is_file=lambda _p: True,
        )
        self.assertEqual(locate("tesseract"), r"D:\tools\tesseract.exe")

    def test_invalid_env_override_does_not_fall_back(self) -> None:
        """Hibás explicit útvonalnál ``None`` jön, nem egy másik, váratlan bináris."""
        locate = doctor.make_locator(
            env={"FCT_FFMPEG": r"D:\nincs\ffmpeg.exe"},
            which=lambda _n: r"C:\path\ffmpeg.exe",
            is_file=lambda _p: False,
        )
        self.assertIsNone(locate("ffmpeg"))

    def test_fallback_path_used_when_not_on_path(self) -> None:
        """PATH-on kívüli, ismert telepítési helyen lévő program is megtalálható."""
        locate = doctor.make_locator(
            env={},
            which=lambda _n: None,
            is_file=lambda p: p == r"C:\X\tesseract.exe",
            fallbacks={"tesseract": (r"C:\X\tesseract.exe",)},
        )
        self.assertEqual(locate("tesseract"), r"C:\X\tesseract.exe")


class CollectReportTest(unittest.TestCase):
    """A teljes jelentés összeállítása szimulált környezetben."""

    def test_missing_hun_makes_report_not_ok(self) -> None:
        """Ha minden program megvan, de a ``hun`` nyelv hiányzik, a jelentés nem OK."""
        report = doctor.collect_report(
            locator=lambda name: f"C:/bin/{name}.exe",
            runner=fake_runner(
                {
                    "-version": "ffmpeg version 7.1",
                    "--version": "tesseract v5.5.3",
                    "--list-langs": LANGS_OUTPUT_ENG_ONLY,
                }
            ),
            on_path=lambda name: f"C:/bin/{name}.exe",
        )
        self.assertEqual(report.missing_languages, ("hun",))
        self.assertFalse(report.ok)

    def test_all_present_is_ok(self) -> None:
        """Minden program és nyelv megléte esetén (és Python >= 3.12) a jelentés OK."""
        report = doctor.collect_report(
            locator=lambda name: f"C:/bin/{name}.exe",
            runner=fake_runner(
                {
                    "-version": "ffmpeg version 7.1",
                    "--version": "tesseract v5.5.3",
                    "--list-langs": "hun\neng\nosd\n",
                }
            ),
            on_path=lambda name: f"C:/bin/{name}.exe",
        )
        self.assertEqual(report.missing_languages, ())
        self.assertEqual(report.ok, report.python_ok)

    def test_missing_programs_reported(self) -> None:
        """Hiányzó programoknál ``found=False`` és minden kötelező nyelv hiányzik."""
        report = doctor.collect_report(
            locator=lambda _n: None, runner=fake_runner({}), on_path=lambda _n: None
        )
        self.assertTrue(all(not c.found for c in report.components))
        self.assertEqual(report.missing_languages, ("hun", "eng"))
        self.assertFalse(report.ok)

    def test_custom_tessdata_dir_is_passed_to_tesseract(self) -> None:
        """Az ``FCT_TESSDATA`` mappa ``--tessdata-dir`` kapcsolóként jut el a Tesseracthoz."""
        seen: list[list[str]] = []

        def runner(command: Sequence[str]) -> str | None:
            """Rögzíti a hívást, és a nyelvlistánál a hun/eng nyelvet adja vissza."""
            seen.append(list(command))
            return "hun\neng\n" if "--list-langs" in command else "v"

        report = doctor.collect_report(
            locator=lambda name: f"C:/bin/{name}.exe",
            runner=runner,
            on_path=lambda name: name,
            tessdata_dir=r"E:\models\tessdata",
            is_dir=lambda _p: True,
        )
        self.assertIn(
            ["C:/bin/tesseract.exe", "--tessdata-dir", r"E:\models\tessdata", "--list-langs"], seen
        )
        self.assertEqual(report.missing_languages, ())
        self.assertEqual(report.tessdata_dir, r"E:\models\tessdata")

    def test_missing_custom_tessdata_dir_does_not_fall_back(self) -> None:
        """Nem létező ``FCT_TESSDATA`` mappánál minden nyelv hiányzik, nincs csendes visszaesés."""
        report = doctor.collect_report(
            locator=lambda name: f"C:/bin/{name}.exe",
            runner=fake_runner({"-version": "x", "--version": "y", "--list-langs": "hun\neng"}),
            on_path=lambda name: name,
            tessdata_dir=r"E:\nincs",
            is_dir=lambda _p: False,
        )
        self.assertEqual(report.missing_languages, ("hun", "eng"))
        self.assertFalse(report.ok)

    def test_off_path_program_is_flagged(self) -> None:
        """PATH-on kívül talált programnál a ``detail`` figyelmeztet."""
        report = doctor.collect_report(
            locator=lambda name: f"C:/bin/{name}.exe",
            runner=fake_runner({"-version": "x", "--version": "y", "--list-langs": "hun\neng"}),
            on_path=lambda _n: None,
        )
        self.assertTrue(all(c.detail and "PATH" in c.detail for c in report.components))


if __name__ == "__main__":
    unittest.main()
