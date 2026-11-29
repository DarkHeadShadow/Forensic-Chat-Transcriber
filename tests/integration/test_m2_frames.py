"""M2 integrációs tesztek: valódi FFmpeg-kódolású videók a teljes képkocka-pipeline-on.

Ellenőrzött követelmények (plan.md 6.1, 6.2, 6.6 és 9. szakasz, M2):
    - PTS: a dekóder PTS-sorozata megegyezik az ffprobe-éval, CFR és VFR esetén is;
      a pozíció pontosan PTS × time_base.
    - Forgatás: az orientált kép pixelpontosan egyezik az FFmpeg automatikus forgatásával.
    - Szintetikus CFR/VFR, gyors görgetés, homály, vágás, sérült és csonkolt videó.
    - Elfogadás: minden mentett képkocka visszakereshető (PNG megvan, hash egyezik,
      az újradekódolt képkocka pixelazonos a PNG-vel); a hiányok (gap) jelölve;
      a RAM-igény nem nő lineárisan a videó hosszával.
    - Idempotencia, megszakítás + explicit resume, záró hash-ellenőrzés, verify.

Előfeltételek:
    ffmpeg/ffprobe elérhető; hiányukban a tesztek kihagyásra kerülnek (skip).
    Minden videó a teszt során, mesterségesen készül (tests_support).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest

from fct_engine.errors import IntegrityError, UsageError
from fct_engine.evidence.hashing import FileDigest, hash_file
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.evidence.verify import verify_case
from fct_engine.selection.config import SelectionConfig
from fct_engine.storage.case import CaseHandle
from fct_engine.video import pipeline
from fct_engine.video.decoder import VideoDecoder
from fct_engine.video.pipeline import CancelledByUser, run_frame_job
from tests_support import (
    EXAMINER,
    VIEWPORT,
    make_chat_canvas,
    ramp,
    render_frames_to_video,
    scroll_frames,
)

#: A repository gyökere.
REPO_ROOT = Path(__file__).resolve().parents[2]

#: Szintetikus vásznak.
CANVAS = make_chat_canvas(seed=1)
DARK = make_chat_canvas(seed=2, dark=True)

#: Forgatókönyvek: név → (képkocka-pozíciók, elmosás, második vászon kezdete).
SCENARIOS: dict[str, tuple[list[int], dict[int, float]]] = {
    "normal": ([0] * 30 + ramp(0, 1500, 60) + [1500] * 30, {}),
    "fast": ([0] * 10 + ramp(0, 3000, 6) + [3000] * 10, {}),
    "blur": ([0] * 15 + ramp(0, 1200, 60) + [1200] * 15, {i: 5.0 for i in range(15, 75)}),
}


@pytest.fixture(scope="module")
def videos(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Az összes tesztvideó egyszeri előállítása (modulszinten)."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or (shutil.which("ffprobe") or os.environ.get("FCT_FFPROBE")) is None:
        pytest.skip("ffmpeg/ffprobe nem érhető el – valós integrációs teszt kihagyva")
    out = tmp_path_factory.mktemp("m2 videók ő")
    result: dict[str, Path] = {}
    for name, (offsets, blur) in SCENARIOS.items():
        result[name] = render_frames_to_video(
            ffmpeg, scroll_frames(CANVAS, offsets, blur), out / f"{name}.mp4"
        )
    result["cut"] = render_frames_to_video(
        ffmpeg, scroll_frames(CANVAS, [0] * 30) + scroll_frames(DARK, [0] * 30), out / "cut.mp4"
    )
    # VFR: a képkockák egy részét kiejtjük, a megmaradók eredeti időbélyeggel.
    result["vfr"] = render_frames_to_video(
        ffmpeg, scroll_frames(CANVAS, ramp(0, 600, 60)), out / "vfr.mkv",
        extra_args=["-vf", "select='not(mod(n\\,4))+between(n\\,20\\,30)'", "-fps_mode", "vfr"],
    )
    # Sérült (középen kinullázott) és csonkolt MKV.
    good = render_frames_to_video(ffmpeg, scroll_frames(CANVAS, ramp(0, 1500, 120)),
                                  out / "ep.mkv")
    data = bytearray(good.read_bytes())
    corrupted = bytearray(data)
    middle = len(corrupted) // 2
    corrupted[middle : middle + 20000] = b"\x00" * 20000
    (out / "serult.mkv").write_bytes(bytes(corrupted))
    (out / "csonkolt.mkv").write_bytes(bytes(data[: int(len(data) * 0.6)]))
    result["corrupted"] = out / "serult.mkv"
    result["truncated"] = out / "csonkolt.mkv"
    # Forgatott változatok (megjelenítési mátrix, újrakódolás nélkül) + FFmpeg referencia.
    base = render_frames_to_video(ffmpeg, scroll_frames(CANVAS, [0] * 3), out / "rot0.mp4")
    for angle in (90, -90, 180):
        rotated = out / f"rot{angle}.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-y", "-display_rotation", str(angle), "-i",
                        str(base), "-c", "copy", str(rotated)], check=True, timeout=120)  # noqa: S603
        subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(rotated), "-frames:v", "1",
                        str(out / f"rot{angle}_ref.png")], check=True, timeout=120)  # noqa: S603
        result[f"rot{angle}"] = rotated
    # Állókép bizonyíték.
    image = out / "kepernyokep.png"
    image.write_bytes(cv2.imencode(".png", scroll_frames(CANVAS, [0])[0])[1].tobytes())
    result["image"] = image
    return result


def read_image(path: Path) -> np.ndarray:
    """Kép beolvasása bájtokként (a ``cv2.imread`` Windowson nem kezeli az ékezetes útvonalat)."""
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    assert image is not None
    return np.asarray(image)


def ffprobe_pts(path: Path) -> list[int]:
    """Független referencia: az ffprobe által jelentett képkocka-PTS-ek."""
    ffprobe = shutil.which("ffprobe") or os.environ["FCT_FFPROBE"]
    out = subprocess.run(  # noqa: S603
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts",
         "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", check=True, timeout=120,
    ).stdout
    return [int(f["pts"]) for f in json.loads(out)["frames"]]


def ingest(case: CaseHandle, path: Path) -> str:
    """Valódi ffprobe-bal felvesz egy fájlt, és visszaadja a bizonyíték azonosítóját."""
    return ingest_file(case, path, examiner=EXAMINER, prober=default_prober()).evidence_id


def process(case: CaseHandle, evidence_id: str, **kwargs: object) -> pipeline.FrameJobResult:
    """A képkocka-feladat futtatása alapprofillal."""
    return run_frame_job(case, evidence_id, examiner=EXAMINER, config=SelectionConfig(),
                         profile="generic", **kwargs)  # type: ignore[arg-type]


# --- Dekóder ----------------------------------------------------------------------


@pytest.mark.parametrize("name", ["normal", "vfr"])
def test_pts_match_ffprobe(videos: dict[str, Path], name: str) -> None:
    """A dekóder PTS-sorozata azonos az ffprobe-éval; a pozíció pontos PTS × time_base."""
    reference = ffprobe_pts(videos[name])
    with VideoDecoder(videos[name]) as decoder:
        frames = [(f.pts, f.time_base, f.position_us) for f in decoder.frames()]
    assert [p for p, _, _ in frames] == reference
    for pts, tb, pos in frames:
        assert tb is not None and pts is not None
        assert pos == round(pts * tb.numerator * 1_000_000 / tb.denominator)
    if name == "vfr":
        # Valóban változó képkockaköz (különben a teszt nem VFR-t mérne).
        steps = {b - a for a, b in zip(reference, reference[1:], strict=False)}
        assert len(steps) > 1


@pytest.mark.parametrize("angle", [90, -90, 180])
def test_rotation_matches_ffmpeg(videos: dict[str, Path], angle: int) -> None:
    """Az orientált képkocka pixelpontosan egyezik az FFmpeg automatikus forgatásával."""
    with VideoDecoder(videos[f"rot{angle}"]) as decoder:
        frame = next(decoder.frames())
    reference = read_image(videos[f"rot{angle}"].with_name(f"rot{angle}_ref.png"))
    assert frame.rotation_deg == angle % 360
    assert frame.image.shape == reference.shape
    assert np.array_equal(frame.image, reference)


# --- Pipeline ---------------------------------------------------------------------


def _frame_rows(case: CaseHandle, job_id: str) -> list[dict[str, object]]:
    """A feladat képkocka-rekordjai, dekódolási sorrendben."""
    return [dict(r) for r in case.conn.execute(
        "SELECT * FROM frames WHERE job_id = ? ORDER BY decode_index", (job_id,))]


def test_normal_scroll_end_to_end(case: CaseHandle, videos: dict[str, Path]) -> None:
    """Normál görgetés: SUCCEEDED, nincs gap, teljes lefedettség, visszakereshető képkockák."""
    evidence_id = ingest(case, videos["normal"])
    result = process(case, evidence_id)
    assert (result.status, result.gaps, result.frames_decoded) == ("SUCCEEDED", (), 120)

    rows = _frame_rows(case, result.job_id)
    offsets = SCENARIOS["normal"][0]
    picked = [offsets[int(r["decode_index"])] for r in rows]  # type: ignore[call-overload]
    max_step = VIEWPORT[1] * (1 - SelectionConfig().min_overlap)
    assert picked[0] == 0 and picked[-1] == 1500
    assert all(b - a <= max_step for a, b in zip(picked, picked[1:], strict=False))

    # Visszakereshetőség: a PNG megvan, hash egyezik, csak olvasható, és az
    # újradekódolt képkocka pixelre azonos vele.
    stored = {int(r["decode_index"]): r for r in rows}  # type: ignore[call-overload]
    evidence_path = case.root / str(case.conn.execute(
        "SELECT stored_relpath FROM evidence").fetchone()[0])
    with VideoDecoder(evidence_path) as decoder:
        for frame in decoder.frames():
            row = stored.get(frame.decode_index)
            if row is None:
                continue
            png = case.root / str(row["png_relpath"])
            assert hash_file(png).sha256 == row["sha256"]
            assert not os.stat(png).st_mode & stat.S_IWRITE
            assert np.array_equal(read_image(png), frame.image)
            assert (row["pts"], row["video_position_us"]) == (frame.pts, frame.position_us)
            assert row["pts_status"] == "present" and row["width"] == 360
    actions = [r[0] for r in case.conn.execute("SELECT action FROM audit_events ORDER BY seq")]
    assert actions[-2:] == ["process_start", "process_complete"]


@pytest.mark.parametrize(("name", "reason"), [("fast", "fast_motion"), ("blur", "blur")])
def test_gaps_recorded(case: CaseHandle, videos: dict[str, Path], name: str, reason: str) -> None:
    """Gyors görgetés / homály: a gap az adatbázisban, a feladathoz kötve rögzül."""
    result = process(case, ingest(case, videos[name]))
    assert result.status == "SUCCEEDED"
    rows = case.conn.execute(
        "SELECT reason, start_us, end_us FROM gaps WHERE job_id = ?", (result.job_id,)
    ).fetchall()
    assert [r[0] for r in rows] == [reason]
    assert rows[0][1] is not None and rows[0][2] > rows[0][1]


def test_cut_without_gap(case: CaseHandle, videos: dict[str, Path]) -> None:
    """Vágás: ``scene_cut`` képkocka, hiány nélkül."""
    result = process(case, ingest(case, videos["cut"]))
    reasons = [r["selection_reason"] for r in _frame_rows(case, result.job_id)]
    assert "scene_cut" in reasons and result.gaps == ()


@pytest.mark.parametrize(
    ("name", "expected"),
    [("corrupted", {"corrupt_frame", "stream_ended_early", "decode_error"}),
     ("truncated", {"stream_ended_early"})],
)
def test_damaged_video_partial(
    case: CaseHandle, videos: dict[str, Path], name: str, expected: set[str]
) -> None:
    """Sérült / csonkolt videó: kontrollált PARTIAL eredmény, a hiány jelölve, nincs összeomlás."""
    result = process(case, ingest(case, videos[name]))
    assert result.status == "PARTIAL"
    assert {g.reason for g in result.gaps} & expected


def test_image_evidence(case: CaseHandle, videos: dict[str, Path]) -> None:
    """Állókép bizonyíték: egyetlen képkocka, ``first_frame`` okkal."""
    result = process(case, ingest(case, videos["image"]))
    assert result.status == "SUCCEEDED" and result.frames_selected == 1


def test_idempotent_rerun(case: CaseHandle, videos: dict[str, Path]) -> None:
    """Azonos bizonyíték + konfiguráció: második futás újrahasznosít, nem duplikál."""
    evidence_id = ingest(case, videos["fast"])
    first = process(case, evidence_id)
    second = process(case, evidence_id)
    assert second.reused and second.job_id == first.job_id
    assert second.frames_selected == first.frames_selected
    assert [g.reason for g in second.gaps] == [g.reason for g in first.gaps]
    total = case.conn.execute("SELECT COUNT(*) FROM frames").fetchone()[0]
    assert total == first.frames_selected


def _cancel_after(count: int) -> Callable[[], bool]:
    """Megszakítás-ellenőrző, amely ``count`` hívás után leállítást kér."""
    calls = [0]

    def check() -> bool:
        """Igazat ad, ha elértük a megadott hívásszámot."""
        calls[0] += 1
        return calls[0] > count

    return check


def test_cancel_and_explicit_resume(case: CaseHandle, videos: dict[str, Path]) -> None:
    """Megszakítás: CANCELLED, nincs képkocka és staging; resume nélkül tilos újrakezdeni."""
    evidence_id = ingest(case, videos["normal"])
    with pytest.raises(CancelledByUser):
        process(case, evidence_id, cancel_check=_cancel_after(10))
    assert case.conn.execute("SELECT status FROM jobs").fetchone()[0] == "CANCELLED"
    assert case.conn.execute("SELECT COUNT(*) FROM frames").fetchone()[0] == 0
    assert list((case.root / "derived" / "frames").iterdir()) == []

    with pytest.raises(UsageError) as info:
        process(case, evidence_id)
    assert info.value.code == "job_incomplete_resume_required"

    resumed = process(case, evidence_id, resume=True)
    assert resumed.status == "SUCCEEDED" and not resumed.reused
    frame_jobs = {r[0] for r in case.conn.execute("SELECT DISTINCT job_id FROM frames")}
    assert frame_jobs == {resumed.job_id}


def test_evidence_changed_during_processing(
    case: CaseHandle, videos: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ha a záró hash eltér: a bizonyíték INVALID, a feladat FAILED, nincs mentett képkocka."""
    evidence_id = ingest(case, videos["fast"])
    monkeypatch.setattr(pipeline, "hash_file",
                        lambda *_a, **_k: FileDigest(1, "0" * 64, None))
    with pytest.raises(IntegrityError) as info:
        process(case, evidence_id)
    assert info.value.code == "evidence_changed_during_processing"
    assert case.conn.execute("SELECT integrity_status FROM evidence").fetchone()[0] == "INVALID"
    assert case.conn.execute("SELECT status FROM jobs").fetchone()[0] == "FAILED"
    assert case.conn.execute("SELECT COUNT(*) FROM frames").fetchone()[0] == 0
    assert list((case.root / "derived" / "frames").iterdir()) == []
    # INVALID bizonyíték nem dolgozható fel újra.
    with pytest.raises(IntegrityError):
        process(case, evidence_id, resume=True)


def test_verify_detects_tampered_frame(case: CaseHandle, videos: dict[str, Path]) -> None:
    """A verify a mentett képkocka-PNG módosítását kimutatja."""
    result = process(case, ingest(case, videos["fast"]))
    assert verify_case(case, examiner=EXAMINER).ok
    row = case.conn.execute(
        "SELECT frame_id, png_relpath FROM frames WHERE job_id = ? LIMIT 1", (result.job_id,)
    ).fetchone()
    png = case.root / str(row[1])
    os.chmod(png, stat.S_IREAD | stat.S_IWRITE)
    with png.open("ab") as handle:
        handle.write(b"\x00")
    report = verify_case(case, examiner=EXAMINER)
    assert not report.ok and report.frames.invalid == (row[0],)


# --- CLI és memória ------------------------------------------------------------------


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    """CLI futtatása külön folyamatban, a munkaterület forrásával."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src" / "engine")
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "fct_engine", *args, "--examiner", "integrációs-teszt"],
        capture_output=True, encoding="utf-8", env=env, timeout=600, check=False,
    )


def test_cli_process(videos: dict[str, Path], tmp_path: Path) -> None:
    """CLI: ``process`` 0 (SUCCEEDED) / 5 (PARTIAL), JSON kimenet, ismételt futás újrahasznosít."""
    case_dir = tmp_path / "cli ügy"
    assert run_cli("case", "init", "--case-dir", str(case_dir)).returncode == 0
    ids = {}
    for name in ("normal", "truncated"):
        out = run_cli("ingest", "--case-dir", str(case_dir), "--input", str(videos[name]), "--json")
        ids[name] = json.loads(out.stdout)["evidence_id"]
    ok = run_cli("process", "--case-dir", str(case_dir), "--evidence-id", ids["normal"], "--json")
    assert ok.returncode == 0, ok.stderr
    assert json.loads(ok.stdout)["status"] == "SUCCEEDED"
    again = run_cli("process", "--case-dir", str(case_dir), "--evidence-id", ids["normal"],
                    "--json")
    assert json.loads(again.stdout)["reused"] is True
    partial = run_cli("process", "--case-dir", str(case_dir), "--evidence-id", ids["truncated"],
                      "--json")
    assert partial.returncode == 5
    assert "stream_ended_early" in {g["reason"] for g in json.loads(partial.stdout)["gaps"]}
    unknown = run_cli("process", "--case-dir", str(case_dir), "--evidence-id", "nincs", "--json")
    assert unknown.returncode == 3 and json.loads(unknown.stdout)["code"] == "evidence_not_found"


#: Gyermekfolyamatban futó mérőszkript: feldolgoz egy videót, majd kiírja a
#: folyamat csúcs-munkakészletét (Windows PeakWorkingSetSize, bájt).
_MEASURE = r"""
import ctypes, ctypes.wintypes as w, sys
from pathlib import Path
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.selection.config import SelectionConfig
from fct_engine.storage.case import init_case
from fct_engine.video.pipeline import run_frame_job
class PMC(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("a", ctypes.c_size_t), ("b", ctypes.c_size_t), ("c", ctypes.c_size_t),
                ("d", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t)]
case = init_case(Path(sys.argv[2]), examiner="mérés")
ev = ingest_file(case, Path(sys.argv[1]), examiner="mérés", prober=default_prober()).evidence_id
result = run_frame_job(case, ev, examiner="mérés", config=SelectionConfig(), profile="generic")
# A típusdeklaráció kötelező: nélküle a 64 bites HANDLE 32 bitre csonkolódik,
# és a hívás csendben meghiúsul (0-t adva) – ez korábban üresen teljesülő
# tesztet okozott.
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
kernel32.GetCurrentProcess.restype = w.HANDLE
psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(PMC), w.DWORD]
psapi.GetProcessMemoryInfo.restype = w.BOOL
pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
    raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo sikertelen")
print(pmc.PeakWorkingSetSize, result.frames_decoded, result.frames_selected)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="A csúcsmemória-mérés Windows API-t használ")
def test_memory_does_not_grow_with_length(tmp_path: Path) -> None:
    """Hatszor hosszabb videó feldolgozása sem igényel érdemben több memóriát.

    Folyamatosan görgetett 10 s és 60 s videó: a csúcs-munkakészlet
    különbsége kicsi, és nem arányos a hosszal.
    """
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg nem érhető el")
    tall = make_chat_canvas(height=20000, seed=5)

    def build(seconds: int) -> Path:
        """Folyamatos, egyenletes görgetésű videó a megadott hosszal."""
        count = seconds * 30
        offsets = ramp(0, min(19000, count * 8), count)
        return render_frames_to_video(ffmpeg, scroll_frames(tall, offsets),
                                      tmp_path / f"hosszu_{seconds}.mp4")

    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src" / "engine")
    peaks = {}
    for seconds in (10, 60):
        video = build(seconds)
        out = subprocess.run(  # noqa: S603
            [sys.executable, "-c", _MEASURE, str(video), str(tmp_path / f"ügy_{seconds}")],
            capture_output=True, encoding="utf-8", env=env, timeout=900, check=True,
        ).stdout.split()
        peaks[seconds] = (int(out[0]), int(out[1]), int(out[2]))
    (short_peak, short_frames, _), (long_peak, long_frames, long_sel) = peaks[10], peaks[60]
    # A mért értékek kiírása a jelentéshez (pytest -s mellett látszik).
    print(f"csúcs-munkakészlet: 10 s = {short_peak / 2**20:.1f} MiB ({short_frames} képkocka), "
          f"60 s = {long_peak / 2**20:.1f} MiB ({long_frames} képkocka, {long_sel} kiválasztva)")
    assert long_frames == 6 * short_frames and long_sel > 20
    # Józansági feltétel: a mérés valódi értéket adott (Python + OpenCV + PyAV
    # betöltve legalább több tíz MiB), így a teszt nem teljesülhet üresen.
    assert short_peak > 30 * 1024 * 1024, peaks
    # Lineáris növekedés esetén a hosszú videó ~6× annyi képkockát tartana
    # memóriában; ehelyett a különbség néhány MiB.
    # Mért (M2, 2026-11-29): 65,0 MiB vs. 66,6 MiB. A küszöb ennek többszöröse.
    assert long_peak - short_peak < 16 * 1024 * 1024, peaks
