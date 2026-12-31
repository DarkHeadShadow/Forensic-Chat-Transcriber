"""M5 integrációs teszt: rekonstrukció arany mintán, a teljes lánccal (mock nélkül).

Ellenőrzött követelmények (plan.md 6.5 és 9. szakasz, M5):
    - Arany mintán helyes sorrend, nincs duplikáció, a források megmaradnak.
    - Két egymás utáni, azonos szövegű és idejű „OK” buborék KÜLÖN üzenet marad.
    - Visszagörgetés után sincs duplikáció.
    - Dátumváltás: a dátumelválasztó szövege az időbélyeg-kontextusba kerül.
    - Chatváltás (vágás): új szegmens, nincs hamis összevonás a két chat közt.
    - Minden observation pontosan egy üzenet forrása (nincs elveszett vagy
      kétszer felhasznált megfigyelés).

Előfeltételek:
    ffmpeg, Tesseract (hun+eng), Windows rendszerbetűk; hiányukban skip.
    A felvétel mesterséges (synthetic_signal, TrueType, magyar szöveg).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from fct_engine.errors import InputError, ProcessingError
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.layout.pipeline import run_layout_job
from fct_engine.ocr.pipeline import run_ocr_job
from fct_engine.ocr.tesseract import create_tesseract_engine
from fct_engine.profile import load_profile
from fct_engine.reconstruction.align import text_similarity
from fct_engine.reconstruction.pipeline import run_reconstruct_job
from fct_engine.storage.case import CaseHandle
from fct_engine.video.pipeline import run_frame_job
from synthetic_signal import Message, render_signal_screen, sample_conversation
from synthetic_text import FONT_DIR, fonts_available
from tests_support import EXAMINER, ramp, render_frames_to_video

FONT = str(FONT_DIR / "segoeui.ttf")
W, H = 1080, 2400


def gold_conversation() -> list[Message]:
    """Az első beszélgetés: két nap, közte két egymás utáni azonos „OK”."""
    messages = sample_conversation(41, count=12, group=False, hungarian=True, features=False)
    messages[0].date_before = "2026. 11. 28."
    messages[6].date_before = "2026. 11. 29."
    ok_a = Message(outgoing=True, lines=["OK"], time="10:15")
    ok_b = Message(outgoing=True, lines=["OK"], time="10:15")
    return messages[:8] + [ok_a, ok_b] + messages[8:]


SECOND = sample_conversation(97, count=6, group=False, hungarian=True, features=False)


@pytest.fixture(scope="module")
def recording(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[str]]:
    """Le-, majd visszagörgetés, utána vágás egy másik chatre; és az arany sor."""
    ffmpeg = shutil.which("ffmpeg") or os.environ.get("FCT_FFMPEG")
    if ffmpeg is None or not fonts_available():
        pytest.skip("ffmpeg vagy a rendszerbetűk nem érhetők el")
    try:
        create_tesseract_engine().info("hun+eng")
    except (ProcessingError, InputError):
        pytest.skip("Tesseract hun+eng nem érhető el")
    gold = gold_conversation()
    offsets = [0] * 8 + ramp(0, 1500, 50) + [1500] * 8 + ramp(1500, 400, 30) + [400] * 8
    frames = [render_signal_screen(gold, width=W, height=H, scroll=o, font_file=FONT)[0]
              for o in offsets]
    frames += [render_signal_screen(SECOND, width=W, height=H, theme="dark",
                                    font_file=FONT)[0]] * 15
    _, truth = render_signal_screen(gold, width=W, height=H, scroll=0, font_file=FONT)
    path = render_frames_to_video(ffmpeg, frames, tmp_path_factory.mktemp("m5 ő") / "gold.mp4")
    # Az arany sor: az első beszélgetés összes üzenetének (tördelt) szövege.
    texts = [render_signal_screen([m], width=W, height=H, font_file=FONT)[1].bubbles[0].body_text
             for m in gold]
    del truth
    return path, texts


def test_gold_reconstruction(case: CaseHandle, recording: tuple[Path, list[str]]) -> None:
    """A teljes lánc az arany mintán: sorrend, azonos OK-k, szegmensek, források, dátum."""
    path, gold_texts = recording
    profile = load_profile("signal-android")
    evidence_id = ingest_file(case, path, examiner=EXAMINER, prober=default_prober()).evidence_id
    frames = run_frame_job(case, evidence_id, examiner=EXAMINER, config=profile.selection,
                           profile=profile.name)
    layout = run_layout_job(case, evidence_id, frames.job_id, examiner=EXAMINER, profile=profile)
    ocr = run_ocr_job(case, evidence_id, layout.job_id, examiner=EXAMINER,
                      engine=create_tesseract_engine(profile.ocr.model_sha256),
                      settings=profile.ocr)
    recon = run_reconstruct_job(case, evidence_id, frames_job_id=frames.job_id,
                                layout_job_id=layout.job_id, ocr_job_id=ocr.job_id,
                                examiner=EXAMINER)
    assert recon.status == "SUCCEEDED"

    segments = case.conn.execute(
        "SELECT conversation_id, segment_index FROM conversations WHERE job_id = ? "
        "ORDER BY segment_index", (recon.job_id,)).fetchall()
    texts_by_segment = [
        [r["text_candidate"] or "" for r in case.conn.execute(
            "SELECT text_candidate FROM messages WHERE conversation_id = ? ORDER BY order_index",
            (s["conversation_id"],))]
        for s in segments]
    # A vágás új szegmenst nyit; a második chat egyik üzenete sem kerül az elsőbe.
    assert len(segments) >= 2, texts_by_segment
    first = texts_by_segment[0]
    # A nézetablak szélén épp csak látszó, szöveg nélküli szelet is üzenet marad (nincs
    # tartalomvesztés), de csak a szegmens szélén állhat, és „partial_only” jelzést kap.
    # Szöveg híján nem párosítható az arany sorral, ezért a sorrendpróbából kimarad.
    flags = [r[0] or "" for r in case.conn.execute(
        "SELECT reconstruction_flags_json FROM messages WHERE conversation_id = ? "
        "ORDER BY order_index", (segments[0]["conversation_id"],))]
    slivers = [i for i, text in enumerate(first) if not text.strip()]
    assert all(i in (0, len(first) - 1) and "partial_only" in flags[i] for i in slivers), (
        slivers, flags)
    first = [text for text in first if text.strip()]
    second_texts = {m.lines[0] for m in SECOND}
    assert not any(t.split("\n")[0] in second_texts for t in first)

    # Az első szegmens üzenetei az arany sor egy összefüggő, rendezett részlete;
    # minden üzenet pontosan egyszer (nincs duplikáció, nincs kimaradás a látott tartományban).
    def best_gold_index(text: str) -> int:
        """A leghasonlóbb arany üzenet indexe."""
        return max(range(len(gold_texts)), key=lambda i: text_similarity(text, gold_texts[i]))

    indices = [best_gold_index(t) for t in first]
    ok_indices = [i for i, t in enumerate(gold_texts) if t == "OK"]
    # Az „OK”-k azonos szövegűek: a sorban pontosan két „OK” üzenet kell legyen.
    assert sum(1 for t in first if t.strip() == "OK") == 2, first
    resolved = [i if gold_texts[i] != "OK" else -1 for i in indices]
    non_ok = [i for i in resolved if i >= 0]
    assert non_ok == sorted(non_ok) and len(non_ok) == len(set(non_ok)), indices
    span = range(min(indices), max(indices) + 1)
    assert len(first) == len(span), (indices, first)
    assert set(ok_indices) <= set(span)

    # Minden observation pontosan egy üzenet forrása.
    observations = case.conn.execute("SELECT COUNT(*) FROM observations WHERE job_id = ?",
                                     (layout.job_id,)).fetchone()[0]
    sources = case.conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT s.observation_id) FROM message_sources s JOIN messages m "
        "ON m.message_id = s.message_id WHERE m.job_id = ?", (recon.job_id,)).fetchone()
    assert sources[0] == sources[1] == observations

    # Dátumváltás: a második nap üzenetei a 2026. 11. 29. dátumot kapják.
    stamps = [r[0] for r in case.conn.execute(
        "SELECT timestamp_normalized FROM messages WHERE conversation_id = ? ORDER BY order_index",
        (segments[0]["conversation_id"],))]
    days = [s[:10] for s in stamps if s]
    assert "2026-11-29" in days
    assert days == sorted(days), days

    # A szegmenshatár gapként rögzül, és az FTS-ben ékezet nélkül is kereshető.
    assert case.conn.execute("SELECT COUNT(*) FROM gaps WHERE job_id = ? AND reason = "
                             "'segment_break'", (recon.job_id,)).fetchone()[0] >= 1
    word = next(w for t in first for w in t.split() if any(c in "őűáé" for c in w))
    import unicodedata

    folded = "".join(c for c in unicodedata.normalize("NFD", word)
                     if not unicodedata.combining(c))
    hits = case.conn.execute("SELECT COUNT(*) FROM messages_fts_folded WHERE "
                             "messages_fts_folded MATCH ?", (f'"{folded}"',)).fetchone()[0]
    assert hits >= 1

    # Ismételt futás: újrahasznosít, nem duplikál.
    again = run_reconstruct_job(case, evidence_id, frames_job_id=frames.job_id,
                                layout_job_id=layout.job_id, ocr_job_id=ocr.job_id,
                                examiner=EXAMINER)
    assert again.reused and again.messages == recon.messages
