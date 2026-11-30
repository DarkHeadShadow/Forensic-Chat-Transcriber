"""A Signal Android layout-adapter egységtesztjei annotált szintetikus képernyőkön.

Ellenőrzött követelmények (plan.md 9. szakasz, M3):
    - „Android light/dark profil, ROI, buborékok, részleges és quote felismerés.”
    - Teszt: több felbontás (720/1080/1440 px), betűméret (0,85/1,0/1,3),
      csoport (avatar, feladócímke), ismeretlen felület.
    - Elfogadás: annotált fixture-ökön bbox/irány mérés (számláló/nevező);
      az ``unsupported`` állapot nem hamis pozitív.

Előfeltételek / korlátok:
    A képernyők a ``synthetic_signal`` generátorral készülnek (nyilvános
    képernyőképek alapján közelített elrendezés). A felismerő és a generátor
    ugyanarra a modellre épül, ezért az itt mért értékek felső becslések; a
    valódi Signal-felvételen mért pontosság az M8 benchmark feladata.
"""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from fct_engine.errors import InputError
from fct_engine.layout.evaluate import LayoutScore, evaluate, iou
from fct_engine.layout.generic import GenericAdapter
from fct_engine.layout.signal_android import (
    SignalAndroidAdapter,
    SignalLayoutConfig,
    layout_config_from_mapping,
)
from synthetic_signal import foreign_screens, render_signal_screen, sample_conversation

#: Tesztmátrix: felbontás × téma × (betűméret, csoport, görgetés).
MATRIX = list(itertools.product(
    [(720, 1600), (1080, 2400), (1440, 3200)],
    ["light", "dark"],
    [(0.85, False, 0), (1.0, True, 450), (1.3, True, 0)],
))


@pytest.fixture(scope="module")
def score() -> LayoutScore:
    """A teljes mátrix összesített mérése (modulszinten egyszer)."""
    adapter = SignalAndroidAdapter()
    total = LayoutScore()
    for (width, height), theme, (font, group, scroll) in MATRIX:
        messages = sample_conversation(1 + int(group) * 7 + scroll, group=group)
        image, truth = render_signal_screen(
            messages, width=width, height=height, theme=theme, font_scale=font, group=group,
            scroll=round(scroll * width / 1080),
        )
        result = adapter.analyze(image)
        assert result.status == "supported", (width, theme, font, result.warnings)
        total.add(evaluate(result, truth.bubbles))
    return total


def test_bubbles_found_exactly(score: LayoutScore) -> None:
    """Minden annotált buborék megtalálva, hamis buborék nélkül; pontos befoglalók."""
    assert score.bubbles.fp == 0 and score.bubbles.fn == 0, score.to_dict()
    assert score.mean_iou >= 0.97 and score.iou_min >= 0.85, score.to_dict()


def test_direction_and_partial_exact(score: LayoutScore) -> None:
    """Irány és csonkoltság minden párosított buboréknál helyes."""
    assert score.direction_correct == score.bubbles.tp
    assert score.partial_correct == score.bubbles.tp


@pytest.mark.parametrize("kind", ["quote", "footer", "sender", "reaction", "avatar"])
def test_subregions(score: LayoutScore, kind: str) -> None:
    """Alrégiók: nincs hamis találat, és legalább 95% felidézés."""
    counter = score.subregions[kind]
    assert counter.fp == 0, (kind, score.to_dict())
    assert counter.recall >= 0.95, (kind, score.to_dict())


def test_attachments_without_false_positive(score: LayoutScore) -> None:
    """Csatolmány: nincs hamis találat; a 18 dp alatti levágott csíkok kimaradhatnak.

    (Dokumentált korlát: a nézetablak szélén 18 dp-nél keskenyebb képcsík
    nem minősül csatolmánynak; a buborék és csonkoltsága ilyenkor is jelölt.)
    """
    counter = score.subregions["attachment"]
    assert counter.fp == 0
    assert counter.recall >= 0.85


@pytest.mark.parametrize("outgoing", [True, False])
@pytest.mark.parametrize("text", ["OK", "Jó", "ok", "Igen"])
def test_narrow_bubble_footer_separated(text: str, outgoing: bool) -> None:
    """Keskeny buborék: a lábléc a legszélesebb sor, mégis lábléc, nem törzssor.

    (M5 mérés során talált hiba: a rövid „OK” buborék láblécét – idő és
    kézbesítési jelzés – a törzsszövegbe olvasztottuk.)
    """
    from synthetic_signal import Message

    image, truth = render_signal_screen(
        [Message(outgoing=not outgoing, lines=["Előtte egy hosszabb üzenet"], time="10:14"),
         Message(outgoing=outgoing, lines=[text], time="10:15")],
        width=1080, height=2400,
    )
    result = SignalAndroidAdapter().analyze(image)
    assert result.status == "supported"
    bubble = result.bubbles[-1]
    assert bubble.footer is not None, (text, outgoing)
    assert len(bubble.text_lines) == 1, (text, outgoing, bubble.text_lines)
    assert iou(bubble.footer, truth.bubbles[-1].footer) >= 0.5  # type: ignore[arg-type]


def test_quote_is_not_separate_bubble() -> None:
    """Az idézet a buborék alrégiója, nem önálló buborék (plan.md 6.3)."""
    from synthetic_signal import Message

    image, truth = render_signal_screen(
        [Message(outgoing=False, lines=["Uzenet 1 lorem"]),
         Message(outgoing=True, lines=["Valasz ok"], quote=("Te", "Uzenet 1 lorem"))],
        width=1080, height=2400,
    )
    result = SignalAndroidAdapter().analyze(image)
    assert len(result.bubbles) == 2
    assert result.bubbles[1].quote is not None
    assert iou(result.bubbles[1].quote, truth.bubbles[1].quote or (0, 0, 1, 1)) > 0.8


@pytest.mark.parametrize("name", sorted(foreign_screens(720, 1600)))
def test_foreign_ui_is_unsupported(name: str) -> None:
    """Ismeretlen felület: ``unsupported`` állapot, egyetlen buborék nélkül."""
    result = SignalAndroidAdapter().analyze(foreign_screens(720, 1600)[name])
    assert result.status == "unsupported"
    assert result.bubbles == ()


def test_landscape_is_unsupported() -> None:
    """Fekvő tájolású kép nem támogatott (plan.md 2.: álló videó)."""
    image, _ = render_signal_screen(sample_conversation(1), width=1080, height=2400)
    result = SignalAndroidAdapter().analyze(np.ascontiguousarray(np.rot90(image)))
    assert result.status == "unsupported" and "landscape_not_supported" in result.warnings


def test_generic_adapter_never_guesses() -> None:
    """A generikus adapter nem talál ki buborékot; a teljes kép a nézetablak."""
    image, _ = render_signal_screen(sample_conversation(1), width=720, height=1600)
    result = GenericAdapter().analyze(image)
    assert (result.status, result.bubbles, result.viewport) == ("generic", (), (0, 0, 720, 1600))
    assert "generic_mode" in result.warnings


@pytest.mark.parametrize(
    ("data", "code"),
    [({"bg_deltaa": 1}, "layout_config_unknown_key"),
     ({"bg_delta": 1.5}, "layout_config_type"),
     ({"min_fill_ratio": 2.0}, "layout_config_invalid"),
     ({"open_dp": True}, "layout_config_type")],
)
def test_layout_config_validation(data: dict[str, object], code: str) -> None:
    """A layout-konfiguráció szigorúan ellenőrzött."""
    with pytest.raises(InputError) as info:
        layout_config_from_mapping(data)
    assert info.value.code == code


def test_iou_and_matching() -> None:
    """IoU értékek és a párosítás számlálói."""
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1.0
    assert iou((0, 0, 10, 10), (10, 10, 5, 5)) == 0.0
    assert iou((0, 0, 10, 10), (5, 0, 10, 10)) == pytest.approx(50 / 150)
    assert SignalLayoutConfig().to_dict()["bg_delta"] == 14


@pytest.mark.parametrize("width", [720, 1080, 1440])
def test_full_date_is_one_separator(width: int) -> None:
    """A „2026. 11. 28.” egyetlen dátumrégió (a szavak közti köz nem bontja szét).

    (M8 benchmark, hangolási rész: 720 px-en a dátum két régióra esett, így a
    teljes dátum nem volt felismerhető, és a normalizálás elmaradt.)
    """
    from synthetic_signal import Message
    from synthetic_text import FONT_DIR, fonts_available

    if not fonts_available():
        pytest.skip("a rendszerbetűk nem érhetők el")
    messages = [Message(outgoing=False, lines=["Első üzenet"], date_before="2026. 11. 28."),
                Message(outgoing=True, lines=["Válasz"])]
    image, truth = render_signal_screen(messages, width=width, height=width * 20 // 9,
                                        font_file=str(FONT_DIR / "segoeui.ttf"))
    result = SignalAndroidAdapter().analyze(image)
    assert len(result.date_separators) == 1, result.date_separators
    found, expected = result.date_separators[0], truth.date_separators[0]
    assert iou(found, expected) >= 0.6, (found, expected)


def test_edge_sliver_is_not_a_date() -> None:
    """A nézetablak szélét érintő folt nem dátumelválasztó (csonkolt, megbízhatatlan)."""
    messages = sample_conversation(3, count=14)
    for scroll in range(0, 900, 37):
        image, truth = render_signal_screen(messages, scroll=scroll)
        result = SignalAndroidAdapter().analyze(image)
        top, bottom = result.viewport[1], result.viewport[1] + result.viewport[3]
        for box in result.date_separators:
            assert top < box[1] and box[1] + box[3] < bottom, (scroll, box)
        assert len(result.date_separators) <= len(truth.date_separators), scroll
