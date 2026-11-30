"""A rekonstrukciós illesztés egységtesztjei (plan.md 9. szakasz, M5 tesztlista).

Ellenőrzött követelmények (plan.md 6.5):
    - „A B C / B C D”: helyes sorrend, a közös elemek egy entitásba kerülnek,
      minden megfigyelés forrásként megmarad;
    - két egymás utáni azonos „OK” buborék KÜLÖN üzenet marad (a szöveg
      önmagában nem von össze; a geometria dönt);
    - visszagörgetés: nincs duplikáció, a sorrend nem változik;
    - dátumváltás: a dátumelválasztó a helyén marad;
    - chatváltás / vágás: új szegmens, nincs hamis összevonás;
    - csak darabokban látott hosszú üzenet: egy entitás, átfedés szerint
      egyesített sorokkal;
    - eltérő idejű azonos szöveg nem vonódik össze;
    - kétértelmű helyzet review-jelzést kap.

Előfeltételek:
    Kép nélküli szimuláció: ismert globális üzenetsorból, adott görgetési
    pozíciókban képzett képkocka-elemsorok (csonkolás a nézetablak szélén).
"""

from __future__ import annotations

from dataclasses import dataclass

from fct_engine.reconstruction.align import (
    FrameView,
    Item,
    ReconConfig,
    _stitch,
    compatibility,
    reconstruct,
)

#: A szimulált nézetablak magassága (px) és sűrűsége (px/dp).
VIEW_H = 1000
PX_PER_DP = 2.5


@dataclass
class Msg:
    """Szimulált üzenet a globális sorban."""

    key: str
    lines: tuple[str, ...]
    direction: str = "incoming"
    time: str | None = "9:00"
    kind: str = "message"
    line_h: int = 50

    @property
    def height(self) -> int:
        """A buborék magassága (sorok + lábléc + margó)."""
        return self.line_h * len(self.lines) + 60


def layout(messages: list[Msg], gap: int = 30) -> list[tuple[Msg, int]]:
    """A globális sor elhelyezése (felső él y koordinátája a vásznon)."""
    y = 20
    placed = []
    for msg in messages:
        placed.append((msg, y))
        y += msg.height + gap
    return placed


def frame(placed: list[tuple[Msg, int]], scroll: int, fid: str) -> FrameView:
    """Képkocka-elemsor a ``scroll`` pozícióban (a nézetablak szélén csonkolva)."""
    items = []
    for msg, y in placed:
        top, bottom = y - scroll, y + msg.height - scroll
        if bottom <= 0 or top >= VIEW_H:
            continue
        pt, pb = top < 0, bottom > VIEW_H
        # A látható sorok: a vágás alá/fölé eső sorok kimaradnak.
        visible = tuple(line for i, line in enumerate(msg.lines)
                        if top + 30 + i * msg.line_h >= 0
                        and top + 30 + (i + 1) * msg.line_h <= VIEW_H)
        items.append(Item(
            key=f"{fid}:{msg.key}", kind=msg.kind, top=max(top, 0), bottom=min(bottom, VIEW_H),  # type: ignore[arg-type]
            direction=msg.direction if msg.kind == "message" else "unknown",
            partial_top=pt, partial_bottom=pb, lines=visible,
            time=None if (pb or msg.kind != "message") else msg.time,
        ))
    return FrameView(fid, None, 0, VIEW_H, PX_PER_DP, tuple(items))


def run(messages: list[Msg], scrolls: list[int]) -> list[list[str]]:
    """Szegmensenként az entitások forrásüzenet-kulcsai (a legteljesebb megfigyelés szerint)."""
    placed = layout(messages)
    frames = [frame(placed, s, f"f{i}") for i, s in enumerate(scrolls)]
    segments = reconstruct(frames)
    return [[e.best.key.split(":")[1] for e in seg.entities] for seg in segments]


def msgs(*specs: str) -> list[Msg]:
    """Rövid jelölés: ``"A"`` → egy soros, egyedi szövegű üzenet."""
    return [Msg(s, (f"Üzenet {s} szövege",), "outgoing" if i % 2 else "incoming",
                f"9:{i:02d}") for i, s in enumerate(specs)]


def test_abc_bcd() -> None:
    """A B C / B C D → A B C D, a közös elemeknek két forrása van."""
    placed = layout(msgs("A", "B", "C", "D"))
    first = frame(placed, 0, "f0")
    keys0 = [i.key for i in first.items]
    assert keys0 == ["f0:A", "f0:B", "f0:C", "f0:D"][:len(keys0)]
    result = run(msgs("A", "B", "C", "D", "E", "F"), [0, 200, 400])
    assert result == [["A", "B", "C", "D", "E", "F"]]


def test_sources_preserved() -> None:
    """Minden megfigyelés forrásként megmarad (nincs eldobott observation)."""
    messages = msgs("A", "B", "C", "D", "E", "F")
    placed = layout(messages)
    frames = [frame(placed, s, f"f{i}") for i, s in enumerate([0, 200, 400])]
    segment = reconstruct(frames)[0]
    total = sum(len(f.items) for f in frames)
    assert sum(len(e.sources) for e in segment.entities) == total


def test_two_identical_ok_stay_separate() -> None:
    """Két egymás utáni, azonos szövegű és idejű „OK” buborék két külön üzenet."""
    messages = [Msg("X", ("Előtte",)), Msg("OK1", ("OK",), time="9:05"),
                Msg("OK2", ("OK",), time="9:05"), Msg("Y", ("Utána szöveg",)),
                Msg("Z", ("Még egy",)), Msg("W", ("Vége",))]
    assert run(messages, [0, 150, 300]) == [["X", "OK1", "OK2", "Y", "Z", "W"]]


def test_three_identical_ok_with_scroll() -> None:
    """Három azonos „OK” görgetés közben sem vonódik össze, és nem duplikálódik."""
    messages = ([Msg("A", ("Kezdet",))]
                + [Msg(f"OK{i}", ("OK",), time="9:05") for i in range(3)]
                + [Msg("B", ("Utolsó",)), Msg("C", ("Lezárás",))])
    assert run(messages, [0, 110, 220, 330]) == [
        ["A", "OK0", "OK1", "OK2", "B", "C"]]


def test_scroll_back_no_duplicates() -> None:
    """Le, majd vissza fel görgetés: nincs duplikáció, a sorrend változatlan."""
    messages = msgs(*"ABCDEFGHIJ")
    assert run(messages, [0, 300, 600, 300, 0, 300]) == [list("ABCDEFGHIJ")]


def test_date_change_kept_in_place() -> None:
    """A dátumelválasztó a két nap üzenetei közt marad, a görgetés után is."""
    messages = [Msg("A", ("Tegnapi",), time="22:10"), Msg("B", ("Késő este",), time="23:59"),
                Msg("D1", ("Nov 21",), kind="date", time=None),
                Msg("C", ("Reggel",), time="7:02"), Msg("E", ("Délelőtt",), time="9:30"),
                Msg("F", ("Dél",), time="12:00")]
    assert run(messages, [0, 250, 450]) == [["A", "B", "D1", "C", "E", "F"]]


def test_chat_change_new_segment() -> None:
    """Chatváltás (teljesen más elemsor): új szegmens, nincs összevonás."""
    first = layout(msgs("A", "B", "C"))
    second = layout([Msg(k, (f"Másik chat {k}",), time=f"8:{i:02d}")
                     for i, k in enumerate("PQR")])
    frames = [frame(first, 0, "f0"), frame(second, 0, "f1")]
    segments = reconstruct(frames)
    assert [[e.best.key.split(":")[1] for e in s.entities] for s in segments] == [
        ["A", "B", "C"], ["P", "Q", "R"]]


def test_same_text_different_time_not_merged() -> None:
    """Azonos szöveg, eltérő idő: kemény ellentmondás → nem ugyanaz az üzenet."""
    a = Item("a", "message", 0, 100, "incoming", lines=("OK",), time="9:00")
    b = Item("b", "message", 0, 100, "incoming", lines=("OK",), time="9:05")
    assert compatibility(a, b, ReconConfig(), PX_PER_DP) is None


def test_long_message_only_partially_visible() -> None:
    """A nézetablaknál magasabb üzenet darabjai egy entitásba, átfedés szerint egyesülve."""
    long_lines = tuple(f"Hosszú sor {i}" for i in range(26))
    messages = [Msg("A", ("Előtte",)), Msg("L", long_lines), Msg("B", ("Utána",))]
    placed = layout(messages)
    frames = [frame(placed, s, f"f{i}") for i, s in enumerate([0, 500, 900])]
    segment = reconstruct(frames)[0]
    keys = [e.best.key.split(":")[1] for e in segment.entities]
    assert keys == ["A", "L", "B"]
    lines, certain = segment.entities[1].merged_lines()
    assert certain and list(lines) == [x for x in long_lines if x in lines]
    assert len(segment.entities[1].sources) == 3


def test_stitch_without_overlap_is_marked() -> None:
    """Átfedés nélküli darabok: jelölt hézag, nem egyértelmű egyesítés."""
    merged, certain = _stitch(["a", "b"], ["x", "y"])
    assert merged == ["a", "b", "[…]", "x", "y"] and not certain
    merged, certain = _stitch(["a", "b", "c"], ["b", "c", "d"])
    assert merged == ["a", "b", "c", "d"] and certain


def test_periodic_identical_messages_flagged_ambiguous() -> None:
    """Periodikus, egyforma üzenetek: a görgetés mértéke nem dönthető el → review.

    Négy azonos „OK” egyenlő közökkel, a második képkocka pontosan egy
    periódussal lejjebb. Több eltolás is minden kemény feltételt teljesít;
    az algoritmus nem dönthet csendben.
    """
    messages = [Msg(f"OK{i}", ("OK",), time="9:05") for i in range(8)]
    placed = layout(messages)
    period = messages[0].height + 30
    frames = [frame(placed, 0, "f0"), frame(placed, period, "f1")]
    segment = reconstruct(frames)[0]
    assert any("ambiguous_alignment" in e.flags for e in segment.entities)


def test_distinct_messages_not_flagged() -> None:
    """Egyértelmű görgetésnél (eltérő szövegek) nincs kétértelműség-jelzés."""
    placed = layout(msgs(*"ABCDEFGH"))
    frames = [frame(placed, s, f"f{i}") for i, s in enumerate([0, 250, 500])]
    segment = reconstruct(frames)[0]
    assert not any(e.flags for e in segment.entities)


def test_one_bad_partial_view_does_not_poison_entity() -> None:
    """Egy csonkolt nézet hibás szövege nem teszi érvénytelenné a helyes párosítást.

    (M8 benchmark, hangolási rész: egy levágott buborékon az idézet feladója
    törzsszövegként jelent meg – „Tag 1 / Idézet” –, ezért az entitás „legjobb” nézete
    nem egyezett a később teljesen látott üzenettel, és egy szomszédos darab
    tévesen összevonódott.) A kemény ellentmondás viszont bármely nézettel kizár.
    """
    from fct_engine.reconstruction.align import Entity, entity_compatibility

    bad = Item("f28:x", "message", 2078, 2208, "incoming", partial_bottom=True,
               lines=("Tag 1", "Idézet"))
    empty = Item("f32:x", "message", 1579, 2208, "incoming", partial_bottom=True, lines=())
    entity = Entity("message", [("f28", bad), ("f32", empty)])
    full = Item("f44:x", "message", 582, 1496, "incoming", lines=("Üzenet 12 árvíztűrő",),
                time="11:24")
    assert compatibility(entity.best, full, ReconConfig(), PX_PER_DP) is None  # a régi szabály
    assert entity_compatibility(entity, full, ReconConfig(), PX_PER_DP) is not None
    timed = Item("f40:x", "message", 0, 400, "incoming", lines=("Üzenet 12 árvíztűrő",),
                 time="11:20")
    entity.sources.append(("f40", timed))
    assert entity_compatibility(entity, full, ReconConfig(), PX_PER_DP) is None


def test_missed_quote_on_partial_piece_still_matches() -> None:
    """Csonkolt darab, amelyen a fel nem ismert idézet törzsszövegnek látszik.

    (M8 benchmark, hangolási rész: a darab megbízható soraiból csak 2/4 volt a
    teljes nézetben, ezért a beszélgetés két szegmensre esett.) Ha a TELJES
    nézet minden sora megvan a darabban, ugyanaz az üzenet; eltérő szövegnél
    továbbra sem.
    """
    whole = Item("a", "message", 820, 1111, "incoming",
                 lines=("Üzenet 7 fűtés jövő perc", "Üzenet 7 őszi őszi"), time="10:49")
    piece = Item("b", "message", 161, 423, "incoming", partial_top=True,
                 lines=("lag c", "Te", "Idézett 6", "Üzenet 7 fűtés jövő perc",
                        "Üzenet 7 őszi őszi"), time="10:49")
    assert compatibility(whole, piece, ReconConfig(), PX_PER_DP) is not None
    other = Item("c", "message", 161, 423, "incoming", partial_top=True,
                 lines=("lag c", "Te", "Idézett 6", "Üzenet 8 kérlek", "Üzenet 8 óra"),
                 time="10:49")
    assert compatibility(whole, other, ReconConfig(), PX_PER_DP) is None


def test_footer_time_with_glued_tick() -> None:
    """A lábléc ideje akkor is kiolvasható, ha az OCR a pipát szóköz nélkül hozzáírja.

    (M8 benchmark: „9:21W”, „9:144” miatt maradt el az idő.) Dátumból vagy más
    számból nem képez időt.
    """
    from fct_engine.reconstruction.pipeline import TIME_RE

    def read(text: str) -> tuple[str, ...] | None:
        """Az óra és a perc, vagy None."""
        match = TIME_RE.search(text)
        return match.groups() if match else None

    assert read("9:21W") == ("9", "21")
    assert read("9:144") == ("9", "14")
    assert read("10:56 44") == ("10", "56")
    assert read("2026.11") is None and read("1:5") is None
