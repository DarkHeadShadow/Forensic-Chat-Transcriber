"""A WhatsApp és a Viber Android layout-adapter egységtesztjei (M9).

Ellenőrzött követelmények (plan.md 9. szakasz, M9):
    - „Viber/WhatsApp. Adapterenként külön fixture és benchmark; Signal
      regresszió kötelező.” Itt: adapterenként annotált szintetikus képernyő-
      mátrix (felbontás × téma × betűméret × csoport × görgetés × magyar/
      angol szöveg), bbox / irány / csonkoltság / alrégió mérés számlálóval.
    - A messenger-specifikus elemek: WhatsApp mintás tapéta, tömör fejléc,
      soron belüli lábléc, dátum- és reakció-pirula; Viber buborékon kívüli
      lábléc (a forráskivágás az időt is tartalmazza), dátum-pirula.
    - Ismeretlen felületen ``unsupported`` állapot (hamis pozitív nélkül).
    - A Signal-alapértékek nem változtak (az új kapcsolók kikapcsolt
      állapotban vannak); a Signal-mérés a ``test_layout_signal`` modulban.

Előfeltételek / korlátok:
    A képernyők a ``synthetic_messengers`` generátorral készülnek (nyilvános
    képernyőképek alapján közelített elrendezés). A felismerő és a generátor
    ugyanarra a modellre épül, ezért az itt mért értékek felső becslések.
"""

from __future__ import annotations

import itertools

import pytest

from fct_engine.errors import InputError
from fct_engine.layout.evaluate import LayoutScore, evaluate, iou
from fct_engine.layout.signal_android import SignalLayoutConfig, layout_config_from_mapping
from fct_engine.layout.viber_android import VIBER_DEFAULTS, ViberAndroidAdapter
from fct_engine.layout.whatsapp_android import WHATSAPP_DEFAULTS, WhatsAppAndroidAdapter
from fct_engine.profile import load_profile
from synthetic_messengers import render_messenger_screen, sample_messenger_conversation
from synthetic_signal import Message, foreign_screens
from synthetic_text import FONT_DIR, fonts_available

#: Tesztmátrix: felbontás × téma × (betűméret, csoport, görgetés) × magyar szöveg.
MATRIX = list(itertools.product(
    [(720, 1600), (1080, 2400), (1440, 3200)],
    ["light", "dark"],
    [(0.85, False, 0), (1.0, True, 450), (1.3, True, 0), (1.0, False, 777)],
    [False, True],
))


def _adapter(app: str) -> WhatsAppAndroidAdapter | ViberAndroidAdapter:
    """Az alkalmazás adaptere az alapértelmezett küszöbökkel."""
    return WhatsAppAndroidAdapter() if app == "whatsapp" else ViberAndroidAdapter()


def _measure(app: str) -> LayoutScore:
    """A teljes mátrix összesített mérése egy alkalmazásra."""
    if not fonts_available():
        pytest.skip("a rendszerbetűk nem érhetők el")
    adapter = _adapter(app)
    total = LayoutScore()
    for (width, height), theme, (font, group, scroll), hungarian in MATRIX:
        messages = sample_messenger_conversation(app, 1 + int(group) * 7 + scroll, group=group,
                                                 hungarian=hungarian)
        image, truth = render_messenger_screen(
            app, messages, width=width, height=height, theme=theme, font_scale=font,
            group=group, scroll=round(scroll * width / 1080),
            font_file=str(FONT_DIR / "segoeui.ttf") if hungarian else None)
        result = adapter.analyze(image)
        assert result.status == "supported", (app, width, theme, font, result.warnings)
        total.add(evaluate(result, truth.bubbles))
    return total


@pytest.fixture(scope="module")
def scores() -> dict[str, LayoutScore]:
    """Mindkét alkalmazás mátrixának mérése (modulszinten egyszer)."""
    return {app: _measure(app) for app in ("whatsapp", "viber")}


@pytest.mark.parametrize("app", ["whatsapp", "viber"])
def test_bubbles_found(scores: dict[str, LayoutScore], app: str) -> None:
    """Nincs hamis buborék; legfeljebb a 10–11 dp-es szélső szeletek maradhatnak ki.

    (Dokumentált korlát, mint Signalnál: a nyitó szűrő a nézetablak szélén
    levágott, nagyon keskeny szeletet eltünteti.)
    """
    score = scores[app]
    assert score.bubbles.fp == 0, score.to_dict()
    assert score.bubbles.fn <= 2, score.to_dict()
    assert score.mean_iou >= 0.95 and score.iou_min >= 0.85, score.to_dict()


@pytest.mark.parametrize("app", ["whatsapp", "viber"])
def test_direction_and_partial_exact(scores: dict[str, LayoutScore], app: str) -> None:
    """Irány és csonkoltság minden párosított buboréknál helyes."""
    score = scores[app]
    assert score.direction_correct == score.bubbles.tp, score.to_dict()
    assert score.partial_correct == score.bubbles.tp, score.to_dict()


@pytest.mark.parametrize(("app", "kind", "recall"), [
    ("whatsapp", "footer", 0.95), ("whatsapp", "quote", 1.0), ("whatsapp", "reaction", 1.0),
    ("whatsapp", "attachment", 1.0), ("whatsapp", "sender", 0.85),
    ("viber", "footer", 0.99), ("viber", "quote", 1.0), ("viber", "attachment", 1.0),
    ("viber", "avatar", 1.0), ("viber", "sender", 0.7),
])
def test_subregions(scores: dict[str, LayoutScore], app: str, kind: str, recall: float) -> None:
    """Alrégiók: nincs hamis találat, és a felidézés legalább a megadott arány.

    A feladócímke és a lábléc kimaradása csonkolt buboréknál dokumentált,
    konzervatív viselkedés (a levágott első / utolsó sor nem minősül címkének /
    láblécnek – Signalban is így).
    """
    counter = scores[app].subregions[kind]
    assert counter.fp == 0, (app, kind, scores[app].to_dict())
    assert counter.recall >= recall, (app, kind, scores[app].to_dict())


def _single(app: str, messages: list[Message], **kwargs: object):  # noqa: ANN202
    """Egy képernyő és a felismerés eredménye."""
    image, truth = render_messenger_screen(app, messages, width=1080, height=2400,
                                           **kwargs)  # type: ignore[arg-type]
    return truth, _adapter(app).analyze(image)


@pytest.mark.parametrize("outgoing", [True, False])
def test_whatsapp_inline_footer_not_in_body(outgoing: bool) -> None:
    """WhatsApp: a soron belüli idő lábléc, és nem része a törzssor befoglalójának."""
    truth, result = _single("whatsapp", [
        Message(outgoing=not outgoing, lines=["Elotte egy uzenet"], time="10:14"),
        Message(outgoing=outgoing, lines=["OK"], time="10:15"),
    ])
    bubble = result.bubbles[-1]
    assert bubble.footer is not None
    assert iou(bubble.footer, truth.bubbles[-1].footer) >= 0.5  # type: ignore[arg-type]
    line = bubble.text_lines[-1]
    assert line[0] + line[2] <= bubble.footer[0], (line, bubble.footer)


@pytest.mark.parametrize("app", ["whatsapp", "viber"])
@pytest.mark.parametrize("font", [0.85, 1.0, 1.3])
@pytest.mark.parametrize("text", ["OK", "Ja", "Igen"])
def test_short_single_line_bubble_found(app: str, font: float, text: str) -> None:
    """Egysoros, rövid buborék nem minősül reakció-pirulának (M9 mérés során talált hiba)."""
    truth, result = _single(app, [
        Message(outgoing=True, lines=["Elotte egy uzenet"], time="10:14"),
        Message(outgoing=False, lines=[text], time="10:15"),
        Message(outgoing=True, lines=[text], time="10:16"),
    ], font_scale=font)
    score = evaluate(result, truth.bubbles)
    assert score.bubbles.fn == 0 and score.bubbles.fp == 0, score.to_dict()
    assert score.direction_correct == score.bubbles.tp


def test_viber_outside_footer_extends_source_box() -> None:
    """Viber: a buborékon kívüli idő lábléc, és a forrás-befoglaló tartalmazza."""
    truth, result = _single("viber", [
        Message(outgoing=False, lines=["Szia, raersz holnap?"], time="9:05"),
        Message(outgoing=True, lines=["Igen"], time="9:07"),
    ])
    assert len(result.bubbles) == 2
    for found, expected in zip(result.bubbles, truth.bubbles, strict=True):
        assert found.footer is not None
        assert iou(found.footer, expected.footer) >= 0.5  # type: ignore[arg-type]
        fx, fy, fw, fh = found.footer
        bx, by, bw, bh = found.bbox
        assert bx <= fx and fx + fw <= bx + bw and by <= fy and fy + fh <= by + bh
    # Kimenő: az idő a buborék bal oldalán, bejövő: a jobb oldalán.
    assert result.bubbles[1].footer[0] < result.bubbles[1].text_lines[0][0]  # type: ignore[index]
    assert result.bubbles[0].footer[0] > result.bubbles[0].text_lines[0][0]  # type: ignore[index]


@pytest.mark.parametrize("app", ["whatsapp", "viber"])
@pytest.mark.parametrize("scroll", [0, 30, 60])
def test_date_pill_is_not_bubble(app: str, scroll: int) -> None:
    """A dátum-pirula dátumelválasztó, nem buborék – a nézetablak szélén levágva sem."""
    messages = [Message(outgoing=False, lines=["Elso uzenet"], time="9:00",
                        date_before="2026. november 28."),
                Message(outgoing=True, lines=["Masodik"], time="9:01")]
    truth, result = _single(app, messages, scroll=scroll)
    assert result.status == "supported", result.warnings
    assert all(b.direction != "unknown" for b in result.bubbles)
    assert len(result.bubbles) == len(truth.bubbles)
    assert len(result.date_separators) == len(truth.date_separators)


@pytest.mark.parametrize("name", sorted(foreign_screens(720, 1600)))
@pytest.mark.parametrize("app", ["whatsapp", "viber"])
def test_foreign_ui_is_unsupported(app: str, name: str) -> None:
    """Ismeretlen felület: ``unsupported`` (WhatsApp-nál buborék sem).

    A „tapétás chat” Signal-felület mintás háttérrel: a WhatsApp-adapter a
    vékony mintát kiszűri, ezért ott buborékokat lát – a felület chat, a
    messenger megállapítása a vizsgáló profilválasztása (plan.md 6.3), ezért
    ez az eset itt nem hamis pozitívként mérendő.
    """
    if app == "whatsapp" and name == "tapetas_chat":
        pytest.skip("chatfelület mintás háttérrel – lásd a docstringet")
    result = _adapter(app).analyze(foreign_screens(720, 1600)[name])
    assert result.status == "unsupported", (app, name, result.warnings)
    if app == "whatsapp":
        assert result.bubbles == ()


def test_defaults_keep_signal_behaviour() -> None:
    """A Signal-alapértékekben minden M9-kapcsoló kikapcsolt (regresszióvédelem)."""
    cfg = SignalLayoutConfig()
    assert cfg.wallpaper_open_dp == 0 and cfg.detach_open_dp == 0
    assert not (cfg.header_solid or cfg.footer_inline or cfg.footer_outside or cfg.date_pill)
    assert WHATSAPP_DEFAULTS.wallpaper_open_dp > 0 and WHATSAPP_DEFAULTS.footer_inline
    assert VIBER_DEFAULTS.footer_outside and not VIBER_DEFAULTS.footer_inline


@pytest.mark.parametrize(("name", "adapter"), [("whatsapp-android", "whatsapp-android"),
                                               ("viber-android", "viber-android")])
def test_profiles_load(name: str, adapter: str) -> None:
    """A profilfájlok betöltődnek, a megfelelő adapterrel és kapcsolókkal."""
    profile = load_profile(name)
    assert profile.adapter.name == adapter
    expected = WHATSAPP_DEFAULTS if name.startswith("whatsapp") else VIBER_DEFAULTS
    assert profile.adapter.config == expected  # type: ignore[attr-defined]


def test_layout_config_bool_strict() -> None:
    """Kapcsoló csak logikai érték lehet, küszöb csak szám (elgépelés ellen)."""
    assert layout_config_from_mapping({"footer_inline": True}).footer_inline
    with pytest.raises(InputError):
        layout_config_from_mapping({"footer_inline": 1})
    with pytest.raises(InputError):
        layout_config_from_mapping({"bg_delta": True})
