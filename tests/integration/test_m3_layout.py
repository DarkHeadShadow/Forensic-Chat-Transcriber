"""M3 integrációs tesztek: Signal layout valódi (x264-kódolású) videón, teljes pipeline-nal.

Ellenőrzött követelmények (plan.md 6.3 és 9. szakasz, M3; 5. és 15. szakasz):
    - A ``process --profile signal-android`` képkockánként layout-eredményt,
      buborékonként observationt (kivágott PNG + hash) és alrégiókat rögzít.
    - A kivágás pixelre azonos a forrás-képkocka PNG azonos területével
      (forrásig visszavezethetőség).
    - Bbox/irány/csonkoltság mérés tömörített videóból kiválasztott képkockákon
      (a ground truth a generátorból, a görgetési pozíció szerint).
    - Módosított képkocka-PNG-n a layout nem fut le (integritás).
    - A verify a módosított kivágást kimutatja; a generikus profil nem talál ki
      buborékot; ismételt futás újrahasznosít.

Előfeltételek:
    ffmpeg elérhető; hiányában a tesztek kihagyásra kerülnek. Minden adat
    mesterséges (synthetic_signal), lásd ott a modell korlátait.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from pathlib import Path

import cv2
import numpy as np
import pytest

from fct_engine.errors import IntegrityError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.evidence.verify import verify_case
from fct_engine.layout.evaluate import LayoutScore, evaluate
from fct_engine.layout.model import BubbleRegion, FrameLayout
from fct_engine.layout.pipeline import run_layout_job
from fct_engine.profile import load_profile
from fct_engine.storage.case import CaseHandle
from fct_engine.video.pipeline import run_frame_job
from synthetic_signal import render_signal_screen, sample_conversation
from tests_support import EXAMINER, ramp, render_frames_to_video

#: Görgetési forgatókönyv: állás, egyenletes görgetés, állás.
OFFSETS = [0] * 12 + ramp(0, 1500, 60) + [1500] * 12

#: Az üzenetsor (csoportos, idézettel, reakcióval, csatolmánnyal).
MESSAGES = sample_conversation(11, count=26, group=True)


@pytest.fixture(scope="module")
def video(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Szintetikus, csoportos Signal-szerű görgetési videó (720×1600, sötét téma)."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or (shutil.which("ffprobe") or os.environ.get("FCT_FFPROBE")) is None:
        pytest.skip("ffmpeg/ffprobe nem érhető el – valós integrációs teszt kihagyva")
    frames = [render_signal_screen(MESSAGES, width=720, height=1600, theme="dark", group=True,
                                   scroll=offset)[0] for offset in OFFSETS]
    return render_frames_to_video(ffmpeg, frames, tmp_path_factory.mktemp("m3 ő") / "signal.mp4")


def process(case: CaseHandle, path: Path, profile_name: str) -> tuple[str, str, str]:
    """Ingest + képkocka-feladat + layout-feladat; (bizonyíték, frames job, layout job)."""
    evidence_id = ingest_file(case, path, examiner=EXAMINER, prober=default_prober()).evidence_id
    profile = load_profile(profile_name)
    frames = run_frame_job(case, evidence_id, examiner=EXAMINER, config=profile.selection,
                           profile=profile_name)
    layout = run_layout_job(case, evidence_id, frames.job_id, examiner=EXAMINER, profile=profile)
    assert layout.status == "SUCCEEDED", layout
    return evidence_id, frames.job_id, layout.job_id


def _read(path: Path) -> np.ndarray:
    """PNG beolvasása bájtokból (ékezetes útvonal miatt)."""
    return np.asarray(cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR))


def _stored_layout(case: CaseHandle, frame_id: str, job_id: str) -> FrameLayout:
    """Az adatbázisból visszaolvasott layout (buborékok + irány + csonkoltság + alrégiók)."""
    layout = case.conn.execute(
        "SELECT * FROM frame_layouts WHERE frame_id = ? AND job_id = ?", (frame_id, job_id)
    ).fetchone()
    bubbles = []
    for obs in case.conn.execute(
        "SELECT * FROM observations WHERE frame_id = ? AND job_id = ? ORDER BY bbox_y",
        (frame_id, job_id),
    ):
        regions = {r["kind"]: (r["bbox_x"], r["bbox_y"], r["bbox_width"], r["bbox_height"])
                   for r in case.conn.execute(
                       "SELECT * FROM layout_regions WHERE observation_id = ? AND kind != "
                       "'text_line'", (obs["observation_id"],))}
        bubbles.append(BubbleRegion(
            bbox=(obs["bbox_x"], obs["bbox_y"], obs["bbox_width"], obs["bbox_height"]),
            direction=obs["direction"], partial_top=bool(obs["is_partial_top"]),
            partial_bottom=bool(obs["is_partial_bottom"]), **regions))
    return FrameLayout(layout["profile"], layout["adapter_version"], layout["status"],
                       layout["theme"], (layout["viewport_x"], layout["viewport_y"],
                                         layout["viewport_width"], layout["viewport_height"]),
                       bubbles=tuple(bubbles))


def test_end_to_end_layout(case: CaseHandle, video: Path) -> None:
    """Teljes folyamat: rekordok, kivágások, és pontosság tömörített videón."""
    _, frames_job, layout_job = process(case, video, "signal-android")
    frames = case.conn.execute(
        "SELECT frame_id, decode_index, png_relpath FROM frames WHERE job_id = ? "
        "ORDER BY decode_index", (frames_job,)).fetchall()
    assert len(frames) >= 3

    total = LayoutScore()
    for frame in frames:
        stored = _stored_layout(case, frame["frame_id"], layout_job)
        assert stored.status == "supported" and stored.theme == "dark"
        _, truth = render_signal_screen(MESSAGES, width=720, height=1600, theme="dark",
                                        group=True, scroll=OFFSETS[frame["decode_index"]])
        total.add(evaluate(stored, truth.bubbles))
        # Kivágás: hash egyezik, csak olvasható, pixelre azonos a képkocka területével.
        image = _read(case.root / frame["png_relpath"])
        for obs in case.conn.execute("SELECT * FROM observations WHERE frame_id = ? AND "
                                     "job_id = ?", (frame["frame_id"], layout_job)):
            crop_path = case.root / obs["crop_relpath"]
            assert hashlib.sha256(crop_path.read_bytes()).hexdigest() == obs["crop_sha256"]
            assert not os.stat(crop_path).st_mode & stat.S_IWRITE
            x, y, w, h = obs["bbox_x"], obs["bbox_y"], obs["bbox_width"], obs["bbox_height"]
            assert np.array_equal(_read(crop_path), image[y:y + h, x:x + w])
            assert obs["layout_profile"] == "signal-android" and obs["text_raw"] is None

    # Tömörítés (x264, 4:2:0) után is: minden buborék, irány, csonkoltság.
    result = total.to_dict()
    assert total.bubbles.fp == 0 and total.bubbles.fn == 0, result
    assert total.direction_correct == total.bubbles.tp, result
    assert total.partial_correct == total.bubbles.tp, result
    assert total.mean_iou >= 0.95, result
    for kind in ("quote", "sender", "reaction", "avatar"):
        assert total.subregions[kind].fp == 0, (kind, result)
    # A dátumelválasztók képkocka-szintű régióként tárolódnak.
    kinds = {r[0] for r in case.conn.execute("SELECT DISTINCT kind FROM layout_regions")}
    assert {"text_line", "footer", "date_separator"} <= kinds


def test_rerun_reuses_layout(case: CaseHandle, video: Path) -> None:
    """Azonos bemenet és profil: a layout-feladat újrahasznosul, nem duplikál."""
    evidence_id, frames_job, layout_job = process(case, video, "signal-android")
    again = run_layout_job(case, evidence_id, frames_job, examiner=EXAMINER,
                           profile=load_profile("signal-android"))
    assert again.reused and again.job_id == layout_job
    count = case.conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]
    assert count == again.observations


def test_tampered_frame_blocks_layout(case: CaseHandle, video: Path) -> None:
    """Módosított képkocka-PNG-n a layout nem fut: integritási hiba, nincs observation."""
    evidence_id = ingest_file(case, video, examiner=EXAMINER, prober=default_prober()).evidence_id
    profile = load_profile("signal-android")
    frames = run_frame_job(case, evidence_id, examiner=EXAMINER, config=profile.selection,
                           profile=profile.name)
    png = case.root / case.conn.execute(
        "SELECT png_relpath FROM frames WHERE job_id = ? LIMIT 1", (frames.job_id,)
    ).fetchone()[0]
    os.chmod(png, stat.S_IREAD | stat.S_IWRITE)
    with png.open("ab") as handle:
        handle.write(b"\x00")
    with pytest.raises(IntegrityError) as info:
        run_layout_job(case, evidence_id, frames.job_id, examiner=EXAMINER, profile=profile)
    assert info.value.code == "frame_png_tampered"
    assert case.conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 0
    assert case.conn.execute(
        "SELECT status FROM jobs WHERE kind = 'layout'").fetchone()[0] == "FAILED"
    assert list((case.root / "derived" / "crops").iterdir()) == []


def test_verify_detects_tampered_crop(case: CaseHandle, video: Path) -> None:
    """A verify a buborék-kivágás módosítását kimutatja."""
    process(case, video, "signal-android")
    assert verify_case(case, examiner=EXAMINER).ok
    row = case.conn.execute("SELECT observation_id, crop_relpath FROM observations LIMIT 1"
                            ).fetchone()
    path = case.root / row[1]
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
    with path.open("ab") as handle:
        handle.write(b"\x00")
    report = verify_case(case, examiner=EXAMINER)
    assert not report.ok and row[0] in report.frames.invalid


def test_generic_profile_does_not_guess(case: CaseHandle, video: Path) -> None:
    """Generikus profil: ``generic`` képkocka-állapot, egyetlen buborék-observation nélkül."""
    _, _, layout_job = process(case, video, "generic")
    statuses = {r[0] for r in case.conn.execute(
        "SELECT status FROM frame_layouts WHERE job_id = ?", (layout_job,))}
    assert statuses == {"generic"}
    assert case.conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0] == 0
