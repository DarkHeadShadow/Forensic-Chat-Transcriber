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
