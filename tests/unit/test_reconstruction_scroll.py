"""A mért görgetésen alapuló illesztés egységtesztjei.

Ellenőrzött követelmények (plan.md 6.5, valós felvételen talált hiba):
    - ismert eltolás mérése képpontokból; ismétlődő, üres vagy eltérő képnél
      nincs mérés (a hamis eltolás hamis összevonást okozna);
    - egy képkockán kimaradó doboz nem töri szét a beszélgetést;
    - azonos „OK” üzenetek külön maradnak;
    - a tartalmi ellentmondás felülírja a mérést.

Előfeltételek:
    Generált képek és kép nélküli elemsorok; külső program nem kell.
"""

from __future__ import annotations

import numpy as np
import pytest

from fct_engine.reconstruction.align import FrameView, Item, reconstruct
from fct_engine.reconstruction.scroll import measure_scroll

#: A szimulált nézetablak magassága és szélessége (px).
H, W = 1200, 720


def _canvas(seed: int, height: int = 3000) -> np.ndarray:
    """Fehér vászon véletlen, egyedi „buborékokkal” és apró mintázattal."""
    rng = np.random.default_rng(seed)
    image = np.full((height, W), 250, np.uint8)
    for top in range(40, height - 140, 170):
        left = int(rng.integers(20, 300))
        noise = rng.integers(0, 2, (25, 90), dtype=np.uint8) * 200
        image[top:top + 125, left:left + 360] = np.kron(noise, np.ones((5, 4), np.uint8))
    return image


@pytest.mark.parametrize("shift", [0, 120, 400, -260])
def test_known_shift_is_measured(shift: int) -> None:
    """A tartalom elmozdulása (``y_aktuális - y_előző``) 2 px pontossággal."""
    canvas = _canvas(1)
    before = canvas[800:800 + H]
    after = canvas[800 - shift:800 - shift + H]
    measured = measure_scroll(before, after)
    assert measured is not None and abs(measured - shift) <= 2


def test_periodic_content_is_not_measured() -> None:
    """Egyforma, szabályosan ismétlődő tartalomnál az eltolás nem dönthető el."""
    tile = np.full((150, W), 250, np.uint8)
    tile[20:110, 60:300] = 40
    tile[40:60, 90:200] = 220
    canvas = np.tile(tile, (20, 1))
    assert measure_scroll(canvas[300:300 + H], canvas[390:390 + H]) is None


def test_unrelated_and_blank_frames_are_not_measured() -> None:
    """Két független képernyő, illetve üres képernyő nem ad eltolást."""
    assert measure_scroll(_canvas(1)[:H], _canvas(2)[:H]) is None
    blank = np.full((H, W), 250, np.uint8)
    assert measure_scroll(blank, blank) is None


def _msg(key: str, top: int, text: str = "", **extra: object) -> Item:
    """Egy 100 px magas teljes buborék."""
    values: dict[str, object] = {"direction": "incoming", "lines": (text,) if text else ()}
    values.update(extra)
    return Item(key=key, kind="message", top=top, bottom=top + 100, **values)  # type: ignore[arg-type]


def _view(name: str, items: list[Item], scroll: float | None) -> FrameView:
    """Képkocka-elemsor mért görgetéssel."""
    return FrameView(name, None, 0, H, 2.0, tuple(items), scroll)


def test_missed_box_does_not_break_or_duplicate() -> None:
    """A középső képkockán kimaradó (szöveg nélküli) fotó egy entitás marad."""
    frames = [
        _view("f1", [_msg("a1", 500), _msg("b1", 700)], None),
        _view("f2", [_msg("b2", 500)], -200),
        _view("f3", [_msg("a3", 100), _msg("b3", 300), _msg("c3", 600)], -200),
    ]
    segments = reconstruct(frames)
    assert len(segments) == 1
    assert [[i.key for _, i in e.sources] for e in segments[0].entities] == [
        ["a1", "a3"], ["b1", "b2", "b3"], ["c3"]]


def test_identical_ok_messages_stay_separate() -> None:
    """Két azonos „OK” a helye alapján két külön üzenet."""
    frames = [
        _view("f1", [_msg("a1", 600, "OK", time="9:00")], None),
        _view("f2", [_msg("a2", 400, "OK", time="9:00"),
                     _msg("b2", 550, "OK", time="9:00")], -200),
    ]
    segments = reconstruct(frames)
    assert [len(e.sources) for e in segments[0].entities] == [2, 1]


def test_contradicting_text_rejects_the_measurement() -> None:
    """Azonos helyen egyértelműen más szöveg: nincs összevonás."""
    frames = [
        _view("f1", [_msg("a1", 500, "holnap tízkor találkozunk")], None),
        _view("f2", [_msg("x2", 300, "küldd el a számlát kérlek")], -200),
    ]
    segments = reconstruct(frames)
    assert len(segments) == 2


def test_unknown_scroll_falls_back_to_content() -> None:
    """Mérés nélkül, közös tartalom híján új szegmens nyílik (mint korábban)."""
    frames = [_view("f1", [_msg("a1", 500, "holnap tízkor találkozunk")], None),
              _view("f2", [_msg("x2", 300, "küldd el a számlát kérlek")], None)]
    assert len(reconstruct(frames)) == 2


def test_textless_photos_are_not_merged_without_measurement() -> None:
    """Mérés nélkül két azonos méretű, szöveg nélküli fotó nem vonódik össze."""
    frames = [_view("f1", [_msg("a1", 500, has_attachment=True)], None),
              _view("f2", [_msg("x2", 630, has_attachment=True)], None)]
    assert len(reconstruct(frames)) == 2


def test_content_alignment_refreshes_cut_positions() -> None:
    """Tartalmi illesztés után a korábban csonkán látott elem helye a teljes nézeté lesz.

    Különben a később felül levágva látott darab nem talál rá, és másodszor is
    üzenetként kerül be (benchmark, 19. videó).
    """
    first = "jövő héten beszélünk"
    second = "hozom a papírokat"
    cut = Item(key="b1", kind="message", top=1100, bottom=H, direction="incoming",
               partial_bottom=True, lines=(first,))
    whole = Item(key="b2", kind="message", top=600, bottom=860, direction="incoming",
                 lines=(first, second))
    tail = Item(key="b3", kind="message", top=0, bottom=160, direction="incoming",
                partial_top=True, lines=(second,))
    frames = [
        _view("f1", [_msg("a1", 800, "holnap tízkor találkozunk"), cut], None),
        _view("f2", [_msg("a2", 300, "holnap tízkor találkozunk"), whole], None),
        _view("f3", [tail], -700),
    ]
    segments = reconstruct(frames)
    assert len(segments) == 1
    assert [[i.key for _, i in e.sources] for e in segments[0].entities] == [
        ["a1", "a2"], ["b1", "b2", "b3"]]
