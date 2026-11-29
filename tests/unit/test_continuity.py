"""A dekódolási folytonosság-figyelő és a gap-összevonás egységtesztjei.

Ellenőrzött követelmények (plan.md 6.1): a dekódolási hibák, sérült
képkockák, CFR időbélyeg-ugrások és a csonkolás nem maradhatnak
elhallgatva; VFR felvétel természetes időköz-változása viszont nem
hamis riasztás.
"""

from __future__ import annotations

from fct_engine.selection.selector import Gap
from fct_engine.video.continuity import ContinuityMonitor, merge_gaps

#: 30 kép/s CFR képkockaköz mikroszekundumban.
STEP = 33_333


def feed(
    monitor: ContinuityMonitor, positions: list[int], corrupt: frozenset[int] = frozenset()
) -> None:
    """Képkocka-pozíciók sorozatát adja a figyelőnek (hiba nélkül)."""
    for i, pos in enumerate(positions):
        monitor.frame(pos, i in corrupt, None)


def test_clean_cfr_stream_has_no_gaps() -> None:
    """Egyenletes CFR stream, a vég a konténer szerinti végen: nincs gap."""
    monitor = ContinuityMonitor()
    feed(monitor, [i * STEP for i in range(60)])
    monitor.finish(60 * STEP, 500_000, None)
    assert monitor.gaps == []


def test_corrupt_run_spans_last_and_next_good() -> None:
    """Sérült szakasz: gap az előtte lévő utolsó és utána következő első ép kocka között."""
    monitor = ContinuityMonitor()
    feed(monitor, [i * STEP for i in range(20)], corrupt=frozenset({10, 11}))
    assert [(g.reason, g.start_us, g.end_us) for g in monitor.gaps] == [
        ("corrupt_frame", 9 * STEP, 12 * STEP)
    ]


def test_timestamp_jump_in_cfr_detected() -> None:
    """CFR streamben hirtelen 1 s-os ugrás (hiányzó képkockák) gapet ad."""
    monitor = ContinuityMonitor()
    positions = [i * STEP for i in range(20)] + [20 * STEP + 1_000_000 + i * STEP for i in range(5)]
    feed(monitor, positions)
    assert [g.reason for g in monitor.gaps] == ["timestamp_jump"]
    assert monitor.gaps[0].start_us == 19 * STEP


def test_vfr_irregular_intervals_not_flagged() -> None:
    """VFR felvétel (szabálytalan közök, álló képnél hosszú szünet) nem hamis riasztás."""
    monitor = ContinuityMonitor()
    positions, pos = [], 0
    for step in [STEP, 2 * STEP, STEP, 5 * STEP, STEP, STEP, STEP, 40 * STEP, STEP, STEP]:
        pos += step
        positions.append(pos)
    feed(monitor, positions)
    assert monitor.gaps == []


def test_decode_error_and_truncation() -> None:
    """Dekóderhiba két ép kocka között, záró hiba és csonkolás külön gapként."""
    monitor = ContinuityMonitor()
    monitor.frame(0, False, None)
    monitor.frame(STEP, False, "decode_error")
    monitor.finish(30 * STEP, 500_000, "demux_error")
    assert [(g.reason, g.start_us, g.end_us) for g in monitor.gaps] == [
        ("decode_error", 0, STEP),
        ("decode_error", STEP, None),
        ("stream_ended_early", STEP, 30 * STEP),
    ]


def test_corrupt_until_end() -> None:
    """A végéig tartó sérült szakasz is lezárul."""
    monitor = ContinuityMonitor()
    feed(monitor, [i * STEP for i in range(5)], corrupt=frozenset({3, 4}))
    monitor.finish(None, 500_000, None)
    assert [(g.reason, g.start_us, g.end_us) for g in monitor.gaps] == [
        ("corrupt_frame", 2 * STEP, 4 * STEP)
    ]


def test_merge_gaps_same_reason_only() -> None:
    """Átfedő azonos okú gapek összevonódnak; eltérő okúak és nem átfedők nem."""
    merged = merge_gaps([
        Gap("corrupt_frame", 100, 300, "a"),
        Gap("blur", 150, 250, "x"),
        Gap("corrupt_frame", 250, 500, "b"),
        Gap("corrupt_frame", 900, 950, "c"),
    ])
    assert [(g.reason, g.start_us, g.end_us) for g in merged] == [
        ("corrupt_frame", 100, 500),
        ("blur", 150, 250),
        ("corrupt_frame", 900, 950),
    ]
