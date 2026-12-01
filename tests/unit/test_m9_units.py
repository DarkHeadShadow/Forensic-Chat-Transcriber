"""M9 egységtesztek a layouton kívüli változásokhoz.

Ellenőrzött követelmények (plan.md 6.2, 6.4, 6.5, 9. szakasz, M9):
    - Képkocka-kiválasztás statikus, halvány mintázatú háttér (WhatsApp
      tapéta) előtt görgő tartalommal: a háttérkisimítás nélkül a becslés
      „nulla eltolást” adna; kisimítással a valódi eltolást méri.
    - A kikapcsolt kisimítás nem kerül a kiválasztási lenyomatba (a Signal és a
      generikus profil idempotencia-kulcsa nem változik).
    - Teljes dátum hónapnévvel (WhatsApp, Viber; magyar és angol alak).
    - OCR: a törzsbe eső lábléc letakarása a kivágás másolatán.
"""

from __future__ import annotations

import numpy as np
import pytest

from fct_engine.ocr.pipeline import _apply_masks, _intersects
from fct_engine.reconstruction.align import (
    Entity,
    FrameView,
    Item,
    ReconConfig,
    compatibility,
    normalize_text,
    reconstruct,
    text_similarity,
    times_conflict,
)
from fct_engine.reconstruction.pipeline import _entity_time, _separatorless_time, parse_full_date
from fct_engine.selection.config import SelectionConfig
from fct_engine.selection.metrics import estimate_overlap, flatten_background


def _scene(shift: int) -> np.ndarray:
    """Bélyegkép: statikus, halvány rácsminta + egy görgő, erős kontrasztú „szövegsáv”."""
    rng = np.random.default_rng(7)
    h, w = 200, 160
    img = np.full((h, w), 230.0, np.float32)
    # Statikus minta (a háttértől ±12 szürkeárnyalat, véletlen pontok, sűrűn).
    dots = rng.random((h, w)) < 0.25
    img[dots] = 218.0
    # Görgő tartalom: egy keskeny sáv sötét „betűkkel” – a kép kis része.
    band = np.full((24, 100), 255.0, np.float32)
    band[6:18, ::7] = 30.0
    top = 120 - shift
    img[top:top + 24, 20:120] = band
    return img


def test_flatten_recovers_scroll_over_static_pattern() -> None:
    """Statikus minta előtt görgő kevés tartalom: kisimítással a valódi eltolás jön ki."""
    a, b = _scene(0), _scene(10)
    plain = estimate_overlap(a, b, 0.05)
    flat = estimate_overlap(a, b, 0.05, flatten_delta=24.0)
    assert abs(plain.dy) < 2, plain  # a statikus minta „győz” (hibás, nulla eltolás)
    assert flat.reliable and abs(flat.dy + 10) < 1.0, flat


def test_flatten_background_keeps_strong_contrast() -> None:
    """A háttérközeli értékek kisimulnak, az erős kontrasztú pixelek maradnak."""
    thumb = np.array([[230, 230, 218, 30], [230, 245, 255, 230]], np.float32)
    out = flatten_background(thumb, 24.0)
    assert out[0, 2] == 230 and out[1, 1] == 230
    assert out[0, 3] == 30 and out[1, 2] == 255


def test_flatten_uses_joint_background_level() -> None:
    """Közös háttérszint mellett a becslés megbízható marad.

    Ha az egyik képen a buborékszín a leggyakoribb, a képenkénti szint eltérő
    kisimítást és hamis maradékot adna (M9 benchmark).
    """
    rng = np.random.default_rng(3)
    h, w = 200, 160
    base = np.full((h + 60, w), 230.0, np.float32)
    base[rng.random(base.shape) < 0.2] = 218.0
    # Nagy, világos „buborék” a vászon alján: az egyik nézetben ez a leggyakoribb érték.
    base[110:250, 10:150] = 248.0
    base[120:240:9, 20:140:6] = 30.0
    a, b = base[0:h], base[40:40 + h]
    est = estimate_overlap(a, b, 0.05, flatten_delta=24.0)
    assert est.reliable and abs(est.dy + 40) < 1.0, est


def test_disabled_flatten_not_in_fingerprint() -> None:
    """Kikapcsolt kisimítás: a kulcs nincs a lenyomatban (régi profilok változatlanok)."""
    assert "motion_flatten_delta" not in SelectionConfig().to_dict()
    assert SelectionConfig(motion_flatten_delta=24.0).to_dict()["motion_flatten_delta"] == 24.0
    assert SelectionConfig().sha256 != SelectionConfig(motion_flatten_delta=24.0).sha256


@pytest.mark.parametrize(("text", "expected"), [
    ("2026. 11. 29.", (2026, 11, 29)),
    ("2026. november 29.", (2026, 11, 29)),
    ("2026. NOVEMBER 29.", (2026, 11, 29)),
    ("November 29, 2026", (2026, 11, 29)),
    ("29 November 2026", (2026, 11, 29)),
    ("2026. márc. 3.", (2026, 3, 3)),
    ("2026. marcius 3.", (2026, 3, 3)),
    ("Nov. 3rd, 2026", (2026, 11, 3)),
    ("Nov 21", None),
    ("Ma", None),
    ("TODAY", None),
    ("2026. ma 3", None),
    (None, None),
])
def test_parse_full_date(text: str | None, expected: tuple[int, int, int] | None) -> None:
    """Számos és hónapnevű (HU/EN) teljes dátum; relatív és év nélküli alak nem teljes."""
    assert parse_full_date(text) == expected


@pytest.mark.parametrize(("footer", "expected"), [
    ("935", "9:35"), ("935A", "9:35"), ("1049 4", "10:49"), ("0935", "09:35"),
    ("9210", None), ("2575", None), ("12", None), ("ab935", None), (None, None),
])
def test_separatorless_time(footer: str | None, expected: str | None) -> None:
    """Kettőspont nélkül olvasott idő: csak a lábléc elején, érvényes értékkel."""
    match = _separatorless_time(footer)
    assert (f"{match.group(1)}:{match.group(2)}" if match else None) == expected


def test_reliable_lines_ignore_ocr_noise() -> None:
    """A 3 betűnél rövidebb sor (pl. „..”) nem megbízható tartalmi bizonyíték."""
    item = Item(key="k", kind="message", top=0, bottom=100, direction="outgoing",
                partial_bottom=True, lines=("..", "Üzenet 7 perc", "csonka"))
    assert item.reliable_lines() == ("Üzenet 7 perc",)


def test_partial_piece_matches_on_time_and_full_text() -> None:
    """Csonkolt darab: azonos idő és erős teljes-szöveg egyezés elég.

    Az egyetlen „megbízható” sor OCR-hibás lehet (M9: „hűtő” ↔ „hutd”);
    eltérő idő mellett viszont nincs illesztés.
    """
    whole = Item(key="a", kind="message", top=0, bottom=200, direction="outgoing",
                 lines=("Üzenet 7 tükörfúrógép ő", "hutd"), time="10:49")
    part = Item(key="b", kind="message", top=0, bottom=170, direction="outgoing",
                partial_top=True, lines=("Uzenet 7 tükörfúrógép ő", "hűtő"), time="10:49")
    assert compatibility(part, whole, ReconConfig(), 3.0) is not None
    other = Item(key="c", kind="message", top=0, bottom=170, direction="outgoing",
                 partial_top=True, lines=("Uzenet 7 tükörfúrógép ő", "hűtő"), time="10:50")
    assert compatibility(other, whole, ReconConfig(), 3.0) is None


@pytest.mark.parametrize(("a", "b", "conflict"), [
    ("11:31", "11:31", False), ("1:31", "11:31", False), ("11:31", "1:31", False),
    ("9:21", "19:21", False), (None, "10:00", False),
    ("11:31", "11:32", True), ("1:31", "12:31", True), ("10:31", "11:31", True),
    ("1:31", "21:32", True),
])
def test_times_conflict(a: str | None, b: str | None, conflict: bool) -> None:
    """Az elveszett vezető számjegy nem ellentmondás, minden más eltérés igen."""
    assert times_conflict(a, b) is conflict


def test_normalize_ignores_accents() -> None:
    """Összevetésnél az ékezet nem számít (OCR-tévesztés), a szóköz egységes."""
    assert normalize_text("  Üzenet  12 ŐSZI ") == normalize_text("Uzenet 12 oszi")
    assert text_similarity("Üzenet 12 ő", "Uzenet 12 6") >= 0.85


def _frame(fid: str, items: list[Item]) -> FrameView:
    """Egyszerű képkocka-nézet a teszthez."""
    return FrameView(fid, None, 100, 1000, 3.0, tuple(items))


def test_alignment_needs_content_evidence() -> None:
    """Egy szöveg és idő nélküli csonkolt darab egyedül nem igazol folytonosságot."""
    a = _frame("a", [Item("a1", "message", 600, 900, "incoming", lines=("Szia, mi újság?",),
                          time="9:00"),
                     Item("a2", "message", 950, 1000, "outgoing", partial_bottom=True)])
    b = _frame("b", [Item("b1", "message", 100, 160, "outgoing", partial_top=True),
                     Item("b2", "message", 200, 400, "incoming", lines=("Teljesen más",),
                          time="9:05")])
    segments = reconstruct([a, b])
    assert len(segments) == 2


def test_entity_time_prefers_longer_on_tie() -> None:
    """Az üzenet ideje: többségi; egyenlőségnél a hosszabb (elveszett számjegy)."""
    one = Item("x", "message", 0, 100, "outgoing", lines=("A",), time="1:31")
    two = Item("y", "message", 0, 100, "outgoing", lines=("A",), time="11:31")
    entity = Entity(kind="message", sources=[("f1", one), ("f2", two)])
    assert _entity_time(entity) == "11:31"
    three = Item("z", "message", 0, 100, "outgoing", lines=("A",), time="1:31")
    entity.sources.append(("f3", three))
    assert _entity_time(entity) == "1:31"


def test_apply_masks_covers_footer_only() -> None:
    """A lábléc helye a kivágás szélének színét kapja; a kivágás eredetije nem változik."""
    crop = np.full((20, 40, 3), 200, np.uint8)
    crop[5:15, 2:10] = 0      # törzsszöveg
    crop[5:15, 30:38] = 0     # lábléc (idő)
    out = _apply_masks(crop, (100, 50), ((130, 55, 8, 10),))
    assert (out[5:15, 30:38] == 200).all()
    assert (out[5:15, 2:10] == 0).all()
    assert (crop[5:15, 30:38] == 0).all()


def test_intersects() -> None:
    """Dobozmetszés: érintkezés nem metszés."""
    assert _intersects((0, 0, 10, 10), (5, 5, 10, 10))
    assert not _intersects((0, 0, 10, 10), (10, 0, 5, 5))
