"""M9 integrációs teszt: WhatsApp és Viber felvétel a teljes lánccal (mock nélkül).

Ellenőrzött követelmények (plan.md 9. szakasz, M9; 6.2–6.5):
    - Adapterenként külön fixture: görgetett, szintetikus WhatsApp- és
      Viber-felvétel a valódi lánccal (képkocka → layout → OCR → rekonstrukció).
    - Egyetlen beszélgetés-szegmens (a WhatsApp statikus tapétája sem okoz
      hamis folytonossági szakadást).
    - Minden üzenet pontosan egyszer, helyes sorrendben, helyes iránnyal és idővel.
    - A soron belüli (WhatsApp) és a buborékon kívüli (Viber) idő nem kerül a
      törzsszövegbe, a hónapnévvel írt teljes dátum normalizálódik.
    - Viber: a forráskivágás (observation) a buborék mellett álló időt is
      tartalmazza (forráskapcsolat).

Előfeltételek:
    ffmpeg, Tesseract (hun+eng), Windows rendszerbetűk; hiányukban skip.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.ocr.tesseract import create_tesseract_engine
from fct_engine.process import run_process
from fct_engine.reconstruction.align import text_similarity
from fct_engine.storage.case import CaseHandle
from synthetic_messengers import render_messenger_screen, sample_messenger_conversation
from synthetic_signal import Message
from synthetic_text import FONT_DIR, fonts_available
from tests_support import EXAMINER, ramp, render_frames_to_video

FONT = str(FONT_DIR / "segoeui.ttf")
W, H = 1080, 2400


def gold(app: str) -> list[Message]:
    """Arany beszélgetés: hónapnevű teljes dátum, két egymás utáni azonos „OK”."""
    msgs = sample_messenger_conversation(app, 61, count=10, hungarian=True, features=False)
    msgs[0].date_before = "2026. november 28."
    msgs[5:5] = [Message(outgoing=True, lines=["OK"], time="10:15"),
                 Message(outgoing=True, lines=["OK"], time="10:15")]
    return msgs


@pytest.fixture(scope="module", params=["whatsapp", "viber"])
def recording(request: pytest.FixtureRequest,
              tmp_path_factory: pytest.TempPathFactory) -> tuple[str, Path, list[Message]]:
    """Le-, majd visszagörgetett felvétel az alkalmazás felületével."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or not fonts_available():
        pytest.skip("ffmpeg vagy a rendszerbetűk nem érhetők el")
    try:
        create_tesseract_engine().info("hun+eng")
    except (ProcessingError, InputError):
        pytest.skip("Tesseract hun+eng nem érhető el")
    app = str(request.param)
    msgs = gold(app)
    offsets = [0] * 8 + ramp(0, 1400, 45) + [1400] * 8 + ramp(1400, 600, 25) + [600] * 6
    frames = [render_messenger_screen(app, msgs, width=W, height=H, scroll=o, font_file=FONT)[0]
              for o in offsets]
    path = render_frames_to_video(ffmpeg, frames, tmp_path_factory.mktemp(f"m9 {app} ő")
                                  / f"{app}.mp4")
    return app, path, msgs


def test_full_chain(case: CaseHandle, recording: tuple[str, Path, list[Message]]) -> None:
    """Egy szegmens; minden üzenet egyszer, sorrendben, iránnyal, idővel; idő nincs a törzsben."""
    app, path, msgs = recording
    evidence_id = ingest_file(case, path, examiner=EXAMINER, prober=default_prober()).evidence_id
    outcome = run_process(case, evidence_id, profile_name=f"{app}-android", examiner=EXAMINER)
    assert outcome.ok
    job = outcome.reconstruct.job_id
    assert outcome.reconstruct.segments == 1, app
    rows = case.conn.execute(
        "SELECT m.* FROM messages m JOIN conversations c ON c.conversation_id = m.conversation_id "
        "WHERE c.job_id = ? ORDER BY m.order_index", (job,)).fetchall()
    gold_texts = [render_messenger_screen(app, [m], width=W, height=H, font_file=FONT)[1]
                  .bubbles[0].body_text for m in msgs]
    indices = [max(range(len(msgs)), key=lambda i, t=r["text_candidate"] or "":
                   text_similarity(t, gold_texts[i]) - abs(i - k) * 1e-6)
               for k, r in enumerate(rows)]
    # Az „OK”-k azonos szövegűek: sorrendjük a pozícióból adódik.
    ok_idx = [i for i, m in enumerate(msgs) if m.lines == ["OK"]]
    found_ok = [k for k, r in enumerate(rows) if (r["text_candidate"] or "").strip() == "OK"]
    assert len(found_ok) == 2, [r["text_candidate"] for r in rows]
    for k, i in zip(found_ok, ok_idx, strict=True):
        indices[k] = i
    assert indices == sorted(indices) and len(set(indices)) == len(indices), indices
    assert indices == list(range(indices[0], indices[0] + len(indices))), indices
    for row, i in zip(rows, indices, strict=True):
        msg = msgs[i]
        assert row["direction"] == ("outgoing" if msg.outgoing else "incoming"), (app, i)
        assert msg.time not in (row["text_candidate"] or ""), (app, row["text_candidate"])
        if row["timestamp_raw"]:
            assert msg.time in row["timestamp_raw"], (app, row["timestamp_raw"], msg.time)
    normalized = [r["timestamp_normalized"] for r in rows if r["timestamp_normalized"]]
    assert normalized and all(n.startswith("2026-11-28T") for n in normalized), normalized


def test_viber_source_crop_contains_time(case: CaseHandle,
                                         recording: tuple[str, Path, list[Message]]) -> None:
    """Viber: a lábléc-régió az observation befoglalóján (a forráskivágáson) belül van."""
    app, path, _msgs = recording
    if app != "viber":
        pytest.skip("csak Viber")
    evidence_id = ingest_file(case, path, examiner=EXAMINER, prober=default_prober()).evidence_id
    outcome = run_process(case, evidence_id, profile_name="viber-android", examiner=EXAMINER)
    rows = case.conn.execute(
        "SELECT o.bbox_x, o.bbox_y, o.bbox_width, o.bbox_height, r.bbox_x AS fx, "
        "r.bbox_y AS fy, r.bbox_width AS fw, r.bbox_height AS fh FROM observations o "
        "JOIN layout_regions r ON r.observation_id = o.observation_id AND r.kind = 'footer' "
        "WHERE o.job_id = ?", (outcome.layout.job_id,)).fetchall()
    assert rows
    for r in rows:
        assert r["bbox_x"] <= r["fx"] and r["fx"] + r["fw"] <= r["bbox_x"] + r["bbox_width"]
        assert r["bbox_y"] <= r["fy"] and r["fy"] + r["fh"] <= r["bbox_y"] + r["bbox_height"]
