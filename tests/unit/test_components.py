"""Opcionális komponensek (PyAV) hiánya – M10 utáni terjesztési modell (ADR 0005).

Ellenőrzött követelmények:
    - a PyAV nem része az FCT csomagnak, ezért a motor modulja (CLI, IPC,
      review, export) PyAV nélkül is betölthető;
    - a videódekódolás hiányzó PyAV-nál érthető, strukturált hibát ad
      (``pyav_missing``), nem ImportError-t.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from fct_engine.errors import InputError
from fct_engine.selection.config import SelectionConfig
from fct_engine.video import pipeline

ENGINE = Path(pipeline.__file__).resolve().parents[2]


def test_engine_loads_without_pyav() -> None:
    """A CLI és az IPC worker betöltése nem importálja a PyAV-ot."""
    code = ("import sys, fct_engine.cli.main, fct_engine.ipc.worker, fct_engine.process\n"
            "print('av' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          check=True, env={"PYTHONPATH": str(ENGINE), "SYSTEMROOT":
                                           __import__("os").environ.get("SYSTEMROOT", "")})
    assert done.stdout.strip() == "False"


def test_decode_reports_missing_pyav(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Hiányzó PyAV: ``pyav_missing`` bemeneti hiba, telepítési útmutatóval."""
    monkeypatch.setitem(sys.modules, "fct_engine.video.decoder", None)
    with pytest.raises(InputError) as info:
        pipeline._decode_and_select(tmp_path / "x.mp4", tmp_path, "job", SelectionConfig(),
                                    None, None, None)
    assert info.value.code == "pyav_missing"


def test_installer_matches_component_manifest() -> None:
    """Az Inno Setup szkript URL-jei és SHA-256 lenyomatai megegyeznek a components.json-nal.

    A telepítő nincs lefordítva (külön jóváhagyás kell), de a rögzített
    lenyomatok eltérése (elírás, részleges frissítés) így is kiderül.
    """
    import json  # noqa: PLC0415
    import re  # noqa: PLC0415

    root = Path(__file__).resolve().parents[2]
    components = {c["name"]: c for c in
                  json.loads((root / "components.json").read_text(encoding="utf-8"))["components"]}
    script = (root / "installer" / "FCT.iss").read_text(encoding="utf-8")

    def define(name: str) -> str:
        """Egy ``#define`` értéke a szkriptből."""
        match = re.search(rf'^#define {name} "([^"]+)"$', script, re.MULTILINE)
        assert match is not None, name
        return match.group(1)

    assert define("PyavUrl") == components["av"]["url"]
    assert define("PyavSha256") == components["av"]["sha256"]
    assert define("FfmpegUrl") == components["ffmpeg"]["url"]
    assert define("FfmpegSha256") == components["ffmpeg"]["sha256"]
    for component in components.values():
        assert re.fullmatch(r"[0-9a-f]{64}", component["sha256"])
        assert component["url"].startswith("https://")
