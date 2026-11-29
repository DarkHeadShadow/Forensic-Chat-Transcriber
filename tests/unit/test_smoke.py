"""M0 smoke tesztek: a csomag importálható és a CLI alapszerződése működik.

Ellenőrzött követelmények:
    - plan.md 9. szakasz, M0: minimális Python csomag és smoke teszt.
    - plan.md 7. szakasz: kilépési kódok (0 siker, 2 hibás paraméter,
      5 részleges eredmény) és gépi JSON kimenet.

Előfeltételek:
    - Az ``fct_engine`` importálható (szerkeszthető telepítés vagy
      ``PYTHONPATH=src/engine``).
    - Külső program (FFmpeg, Tesseract) NEM szükséges: a ``doctor`` hiányzó
      komponensnél is lefut, csak 5-ös kóddal.

A tesztek ``unittest`` stílusúak, így pytest nélkül is futtathatók
(``python -m unittest``), ami M0-ban fontos, mert fejlesztői csomagot
jóváhagyás nélkül nem telepítünk.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import fct_engine
from fct_engine.cli.exit_codes import ExitCode

#: A repository gyökere (tests/unit/ -> két szinttel feljebb).
REPO_ROOT = Path(__file__).resolve().parents[2]

#: Időkorlát a CLI alfolyamatokhoz másodpercben; a doctor külső programokat
#: kérdezhet le (egyenként max. 15 s), ezért bőven felülről becsült.
CLI_TIMEOUT_S = 120


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """Elindítja a ``python -m fct_engine`` parancsot külön folyamatban.

    A külön folyamat a valódi belépési pontot, a kilépési kódot és a
    stdout/stderr szétválasztását teszteli, nem csak a Python függvényt.

    Args:
        *args: A CLI argumentumai.

    Returns:
        A lefutott folyamat eredménye (UTF-8 dekódolt kimenettel).
    """
    env = dict(os.environ)
    # A forráskönyvtárat a PYTHONPATH elejére tesszük, így telepítés nélkül
    # is a munkaterület aktuális kódja fut.
    src = str(REPO_ROOT / "src" / "engine")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "fct_engine", *args],
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=CLI_TIMEOUT_S,
        check=False,
    )


class PackageSmokeTest(unittest.TestCase):
    """A csomag alapvető importálhatósága és metaadatai."""

    def test_version_is_semver_like(self) -> None:
        """A verzió három pontokkal elválasztott egész számból áll."""
        parts = fct_engine.__version__.split(".")
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(p.isdigit() for p in parts))

    def test_pipeline_id_contains_version(self) -> None:
        """A pipeline-azonosító tartalmazza a verziót (idempotencia-kulcs alapja)."""
        self.assertIn(fct_engine.__version__, fct_engine.PIPELINE_ID)

    def test_exit_codes_match_contract(self) -> None:
        """A kilépési kódok számértékei megegyeznek a plan.md 7. szakaszával."""
        self.assertEqual(
            {e.name: int(e) for e in ExitCode},
            {
                "SUCCESS": 0,
                "USAGE_ERROR": 2,
                "INPUT_OR_INTEGRITY_ERROR": 3,
                "PROCESSING_ERROR": 4,
                "PARTIAL_RESULT": 5,
                "CANCELLED": 130,
            },
        )


class CliSmokeTest(unittest.TestCase):
    """A CLI valódi folyamatként indítva."""

    def test_version_flag(self) -> None:
        """A ``--version`` 0-val lép ki és kiírja a verziót."""
        result = run_cli("--version")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(fct_engine.__version__, result.stdout)

    def test_missing_command_is_usage_error(self) -> None:
        """Alparancs nélkül 2-es (hibás paraméter) kódot kapunk, nem csendes sikert."""
        result = run_cli()
        self.assertEqual(result.returncode, int(ExitCode.USAGE_ERROR))

    def test_unknown_command_is_usage_error(self) -> None:
        """Még nem implementált parancs (pl. ``process``) 2-es kóddal elutasított."""
        result = run_cli("process")
        self.assertEqual(result.returncode, int(ExitCode.USAGE_ERROR))

    def test_doctor_json_contract(self) -> None:
        """A ``doctor --json`` érvényes JSON-t ad a stdout-ra, ismert kulcsokkal.

        Várt eredmény: kilépési kód 0 (minden rendben) vagy 5 (hiányzó
        komponens); a JSON ``ok`` mezője összhangban van a kilépési kóddal.
        """
        result = run_cli("doctor", "--json")
        self.assertIn(
            result.returncode, (int(ExitCode.SUCCESS), int(ExitCode.PARTIAL_RESULT)), result.stderr
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["schema"], "fct.doctor/1")
        self.assertEqual(data["engine_version"], fct_engine.__version__)
        self.assertEqual(
            {c["name"] for c in data["components"]}, {"ffmpeg", "ffprobe", "tesseract"}
        )
        self.assertEqual(data["ok"], result.returncode == int(ExitCode.SUCCESS))

    def test_doctor_text_output(self) -> None:
        """A szöveges ``doctor`` kimenet magyar összegzést tartalmaz, hibátlan UTF-8-cal."""
        result = run_cli("doctor")
        self.assertIn("Összegzés:", result.stdout)


if __name__ == "__main__":
    unittest.main()
