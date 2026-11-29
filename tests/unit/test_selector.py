"""Az adaptív képkocka-kiválasztó egységtesztjei szintetikus képsorokon.

Ellenőrzött követelmények (plan.md 6.2 és 9. szakasz, M2 tesztlista):
    - normál görgetés: teljes lefedettség (a szomszédos kiválasztások
      átfednek), gap nélkül;
    - gyors görgetés: ``fast_motion`` gap a pontos intervallummal;
    - homály: homályos képkocka nem választható, ``blur`` gap;
    - vágás: ``scene_cut`` kiválasztás, gap nélkül;
    - állókép: nincs ismételt kiválasztás, nyugalomban ≤ 2 kép/s;
    - a felvétel görgetés közben ér véget: ``final_frame``;
    - sérült képkocka nem választható.

Előfeltételek:
    A képkockák közvetlenül a szintetikus vászonból készülnek (kódolás
    nélkül), így a görgetési pozíció minden képkockánál pontosan ismert.
    A valódi kódolás/dekódolás útja: tests/integration/test_m2_frames.py.
"""

from __future__ import annotations

import cv2
import numpy as np

from fct_engine.selection.config import SelectionConfig
from fct_engine.selection.selector import FrameSelector
from tests_support import VIEWPORT, make_chat_canvas, ramp, scroll_frames

#: Képkocka-időköz 30 kép/s mellett, mikroszekundumban.
FRAME_US = 33_333

#: Közös tesztvásznak.
CANVAS = make_chat_canvas(seed=1)
DARK = make_chat_canvas(seed=2, dark=True)


def run(
    frames: list[np.ndarray], corrupt: set[int] | None = None
) -> tuple[list[tuple[int, str]], FrameSelector]:
    """Végigfuttatja a selectort; visszaadja a (sorszám, ok) kiválasztásokat."""
    selector = FrameSelector(SelectionConfig())
    chosen: list[tuple[int, str]] = []
    for i, frame in enumerate(frames):
        decision = selector.observe(frame, i * FRAME_US, corrupt=i in (corrupt or set()))
        if decision.selected:
            chosen.append((i, str(decision.reason)))
    final = selector.finish()
    if final is not None:
        chosen.append((len(frames) - 1, final))
    return chosen, selector


def test_normal_scroll_full_coverage() -> None:
    """Normál görgetés: minden tartalomsor legalább egy kiválasztott képen látszik."""
    offsets = [0] * 30 + ramp(0, 1500, 60) + [1500] * 30
    chosen, selector = run(scroll_frames(CANVAS, offsets))
    assert selector.gaps == []
    picked = [offsets[i] for i, _ in chosen]
    assert picked[0] == 0 and picked[-1] == 1500
    # A szomszédos kiválasztások legalább min_overlap arányban fedik egymást.
    max_step = VIEWPORT[1] * (1 - SelectionConfig().min_overlap)
    assert all(b - a <= max_step for a, b in zip(picked, picked[1:], strict=False))


def test_fast_scroll_marks_gap() -> None:
    """Túl gyors görgetés: ``fast_motion`` gap az utolsó jó és az új kép között."""
    offsets = [0] * 10 + ramp(0, 3000, 6) + [3000] * 10
    chosen, selector = run(scroll_frames(CANVAS, offsets))
    reasons = {g.reason for g in selector.gaps}
    assert reasons == {"fast_motion"}
    gap = selector.gaps[0]
    assert gap.start_us == 0 and gap.end_us is not None and gap.end_us >= 11 * FRAME_US
    # A gyors szakasz minden látható képkockája kiválasztásra kerül.
    assert {i for i, r in chosen if r == "discontinuity"} >= {11, 12, 13, 14, 15}


def test_blurred_scroll_marks_blur_gap() -> None:
    """Homályos görgetés: homályos kép nem kerül kiválasztásra, ``blur`` gap keletkezik."""
    offsets = [0] * 15 + ramp(0, 1200, 60) + [1200] * 15
    blur = {i: 5.0 for i in range(15, 75)}
    chosen, selector = run(scroll_frames(CANVAS, offsets, blur))
    assert all(not 15 <= i < 75 for i, _ in chosen)
    assert [g.reason for g in selector.gaps] == ["blur"]


def test_cut_detected_without_gap() -> None:
    """Felületváltás (világos → sötét): ``scene_cut``, és nem jelez hiányt."""
    frames = scroll_frames(CANVAS, [0] * 30) + scroll_frames(DARK, [0] * 30)
    chosen, selector = run(frames)
    assert (30, "scene_cut") in chosen
    assert selector.gaps == []


def test_same_look_jump_is_conservative_gap() -> None:
    """Azonos megjelenésű, nem követhető váltás konzervatívan gap, nem vágás.

    Példa: másik chat ugyanabban a témában. Gapként jelöljük, hogy a vizsgáló
    ellenőrizze.
    """
    frames = scroll_frames(CANVAS, [0] * 20) + scroll_frames(make_chat_canvas(seed=9), [0] * 20)
    chosen, selector = run(frames)
    assert (20, "discontinuity") in chosen
    assert [g.reason for g in selector.gaps] == ["fast_motion"]


def test_static_video_selected_once() -> None:
    """5 s változatlan kép: egyetlen kiválasztás (nincs fölösleges ismétlés)."""
    chosen, selector = run(scroll_frames(CANVAS, [500] * 150))
    assert chosen == [(0, "first_frame")]
    assert selector.gaps == []


def test_small_in_place_change_selected() -> None:
    """Helyben megjelenő reakció (a kép töredéke) új információként kiválasztásra kerül.

    A teljes képre átlagolt különbség erre vak (~0,0005); a cellánkénti
    helyi mérés teszi kimutathatóvá (plan.md 2.: reakciók rögzítése).
    """
    base = scroll_frames(CANVAS, [0])[0]
    reacted = base.copy()
    cv2.circle(reacted, (60, 300), 11, (60, 180, 250), -1)
    cv2.putText(reacted, "2", (76, 306), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (40, 40, 40), 1,
                cv2.LINE_AA)
    chosen, selector = run([base] * 20 + [reacted] * 20)
    assert (20, "content_change") in chosen
    assert selector.gaps == []


def test_static_rate_limited_to_two_per_second() -> None:
    """Nyugalomban folyamatosan változó tartalom (gépelés) mellett is legfeljebb 2 kép/s."""
    base = scroll_frames(CANVAS, [0])[0]
    frames = []
    for i in range(60):
        frame = base.copy()
        # A beviteli mezőben képkockánként hosszabbodó, generált szöveg.
        cv2.rectangle(frame, (10, 596), (350, 632), (240, 240, 240), -1)
        cv2.putText(frame, "Uzenet " + "x" * (i // 2), (18, 620), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (20, 20, 20), 1, cv2.LINE_AA)
        frames.append(frame)
    chosen, _ = run(frames)
    times = [i * FRAME_US for i, r in chosen if r == "content_change"]
    # 2 s folyamatos helyi változás: a korláttal együtt is több kiválasztás
    # kell (ez véd az ellen, hogy a teszt kiválasztás nélkül „üresen” teljesüljön).
    assert len(times) >= 3
    assert all(b - a >= 500_000 for a, b in zip(times, times[1:], strict=False))
    assert len(chosen) <= 1 + 60 * FRAME_US / 500_000 + 1


def test_video_ending_mid_scroll_selects_final_frame() -> None:
    """Görgetés közben véget érő felvétel: az utolsó képkocka ``final_frame``-ként bekerül."""
    offsets = ramp(0, 240, 120)
    chosen, selector = run(scroll_frames(CANVAS, offsets))
    assert chosen[-1] == (119, "final_frame")
    assert selector.gaps == []


def test_corrupt_frames_never_selected() -> None:
    """Sérültnek jelölt képkocka nem választható; a kimaradás ``corrupt_frame`` gap."""
    offsets = [0] * 10 + ramp(0, 1200, 40) + [1200] * 10
    corrupt = set(range(10, 50))
    chosen, selector = run(scroll_frames(CANVAS, offsets), corrupt)
    assert all(i not in corrupt for i, _ in chosen)
    assert [g.reason for g in selector.gaps] == ["corrupt_frame"]


def test_all_blurred_video_is_one_gap() -> None:
    """Ha egyetlen használható képkocka sincs, a teljes felvétel egy gap."""
    frames = scroll_frames(CANVAS, [0] * 20, {i: 6.0 for i in range(20)})
    chosen, selector = run(frames)
    assert chosen == []
    assert [(g.reason, g.start_us, g.end_us) for g in selector.gaps] == [
        ("blur", 0, 19 * FRAME_US)
    ]
