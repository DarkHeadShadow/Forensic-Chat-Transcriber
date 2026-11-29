"""M1 integrációs teszt: valódi ffmpeg/ffprobe és a CLI külön folyamatként.

Ellenőrzött követelmények (plan.md 9. szakasz, M1 és 7. szakasz):
    - Szintetikus videó és kép teljes útja: ``case init`` → ``ingest`` →
      ``verify``, unicode útvonalakon, valós ffprobe metaadattal.
    - Sérült videó (nem dekódolható bájtok) elutasítva, 3-as kóddal.
    - Duplikált import 0-s kód, ``duplicate: true``.
    - A munkapéldány módosítását a ``verify`` 3-as kóddal jelzi.
    - Az eredeti forrás a teljes folyamat alatt változatlan.

Előfeltételek:
    ffmpeg és ffprobe elérhető (PATH vagy FCT_FFMPEG/FCT_FFPROBE);
    hiányukban a tesztek kihagyásra kerülnek (skip), ami a futás
    összegzésében látszik. Mock itt nem használható (plan.md 14. szakasz).
"""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from fct_engine.evidence.hashing import hash_file
from tests_support import make_synthetic_video

#: A repository gyökere.
REPO_ROOT = Path(__file__).resolve().parents[2]


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """Futtatja a CLI-t külön folyamatban, a munkaterület forrásával.

    Args:
        *args: CLI argumentumok.

    Returns:
        A lefutott folyamat (UTF-8 kimenettel).
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src" / "engine") + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run(
        [sys.executable, "-m", "fct_engine", *args, "--examiner", "integrációs-teszt"],
        capture_output=True,
        encoding="utf-8",
        env=env,
        timeout=300,
        check=False,
    )


@pytest.fixture
def media(ffmpeg: str, ffprobe: str, tmp_path: Path) -> dict[str, Path]:
    """Szintetikus videó, PNG kép és sérült „videó” unicode mappában.

    Az ``ffprobe`` fixture-t azért kérjük, hogy hiánya esetén a teszt
    kihagyásra kerüljön, ne hibával álljon le.
    """
    del ffprobe
    folder = tmp_path / "forrás mappa ő"
    video = make_synthetic_video(ffmpeg, folder / "képernyőfelvétel 📱.mp4")
    image = folder / "képernyőkép.png"
    subprocess.run(  # noqa: S603 - rögzített argumentumlista, shell nélkül
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=360x640",
         "-frames:v", "1", str(image)],
        check=True,
        timeout=120,
    )
    broken = folder / "sérült.mp4"
    broken.write_bytes(b"\x00\x00\x00\x18ftypmp42" + os.urandom(4096))
    return {"video": video, "image": image, "broken": broken}


def test_full_m1_flow(media: dict[str, Path], tmp_path: Path) -> None:
    """Teljes M1 folyamat valódi eszközökkel, a forrás érintetlenségével."""
    case_dir = tmp_path / "ügyek" / "Demó ügy"
    source_hashes = {k: hash_file(p).sha256 for k, p in media.items()}

    init = run_cli("case", "init", "--case-dir", str(case_dir), "--name", "Demó", "--json")
    assert init.returncode == 0, init.stderr
    case_id = json.loads(init.stdout)["case_id"]

    # Videó és kép import, valós ffprobe metaadattal.
    for key, kind in (("video", "video"), ("image", "image")):
        result = run_cli("ingest", "--case-dir", str(case_dir), "--input", str(media[key]),
                         "--sha512", "--json")
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data["media_kind"] == kind
        assert data["sha256"] == source_hashes[key]
        assert data["duplicate"] is False

    # Duplikált import.
    dup = run_cli("ingest", "--case-dir", str(case_dir), "--input", str(media["video"]), "--json")
    assert dup.returncode == 0 and json.loads(dup.stdout)["duplicate"] is True

    # Sérült videó: 3-as kód, strukturált JSON hiba.
    bad = run_cli("ingest", "--case-dir", str(case_dir), "--input", str(media["broken"]), "--json")
    assert bad.returncode == 3, bad.stdout
    assert json.loads(bad.stdout)["code"] in {"media_unreadable", "media_no_video_stream"}

    # A tárolt ffprobe JSON valódi stream-adatot tartalmaz.
    import sqlite3

    db_path = case_dir / "db" / "case.sqlite"
    with sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True) as conn:
        rows = conn.execute("SELECT media_kind, ffprobe_json FROM evidence").fetchall()
    assert len(rows) == 2
    for _kind, probe_json in rows:
        streams = json.loads(probe_json)["streams"]
        assert any(s.get("codec_type") == "video" and s.get("width") == 360 for s in streams)

    # Verify: érintetlen ügy, forrásellenőrzéssel.
    ok = run_cli("verify", "--case-dir", str(case_dir), "--check-source", "--json")
    assert ok.returncode == 0, ok.stdout
    report = json.loads(ok.stdout)
    assert report["case_id"] == case_id and report["ok"] is True
    assert {e["source_status"] for e in report["evidence"]} == {"MATCH"}

    # A munkapéldány módosítása → verify 3-as kód.
    stored = next((case_dir / "evidence").iterdir())
    os.chmod(stored, stat.S_IREAD | stat.S_IWRITE)
    with stored.open("ab") as handle:
        handle.write(b"\x00")
    tampered = run_cli("verify", "--case-dir", str(case_dir), "--json")
    assert tampered.returncode == 3
    assert "INVALID" in {e["status"] for e in json.loads(tampered.stdout)["evidence"]}

    # Az eredeti forrásfájlok a teljes folyamat után is változatlanok.
    assert {k: hash_file(p).sha256 for k, p in media.items()} == source_hashes


def test_case_init_refuses_non_empty(tmp_path: Path) -> None:
    """Nem üres mappára a ``case init`` 3-as kóddal, strukturált hibával áll le."""
    target = tmp_path / "foglalt"
    target.mkdir()
    (target / "x.txt").write_text("adat", encoding="utf-8")
    result = run_cli("case", "init", "--case-dir", str(target), "--json")
    assert result.returncode == 3
    assert json.loads(result.stdout)["code"] == "case_dir_not_empty"
