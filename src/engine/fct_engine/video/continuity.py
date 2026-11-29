"""A dekódolt képkocka-folyam folytonosságának figyelése (integritási gapek).

Cél:
    A plan.md 6.1 szakasza: „A dekódolás hibáinál jelölj hiányt; ne hallgass
    el sérült szakaszt.” Ez a modul a *tartalomtól független*, dekódolási
    szintű hiányokat rögzíti; a tartalmi lefedettségi hiányokat (homály,
    gyors görgetés) a ``selection.selector`` kezeli.

Észlelt esetek:
    - ``decode_error``: a dekóder/demuxer hibát jelzett két ép képkocka között.
    - ``corrupt_frame``: a dekóder hibaelrejtéssel (concealment) készült,
      sérültnek jelölt képkockát adott; a tartalom nem hiteles. A gap a
      sérült szakasz előtti utolsó és utáni első ép képkocka között van.
      M2 mérés: középen sérült MKV-nál a dekóder egyetlen képkockát jelölt
      sérültnek, utána 1,07 s hiányzott hiba nélkül – ezt a gap lefedi.
    - ``timestamp_jump``: állandó képkockasebességű (CFR) szakaszban hirtelen,
      a megszokott képkockaköz többszörösét kitevő ugrás – valószínű
      adatvesztés. VFR felvételnél (pl. Android képernyőfelvétel álló
      képnél) a változó köz normális, ott ezt nem jelezzük.
    - ``stream_ended_early``: az utolsó képkocka jóval a konténer szerinti
      vég előtt van (csonkolt fájl).

Korlátozások:
    A CFR-felismerés heurisztika: legalább ``min_deltas`` egyenletes
    (±``cfr_tolerance``) közt vár, mielőtt ugrást jelezne. Egy szándékosan
    VFR-ként kódolt, de egyenletesen induló felvételnél téves riasztás
    lehetséges; ez konzervatív irányú (hiányt jelez), és a vizsgáló ellenőrzi.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fct_engine.selection.selector import Gap

#: Ezek az okok dekódolási/integritási problémát jelentenek: a feladat
#: állapota ilyenkor PARTIAL (a tartalmi lefedettségi gap nem az).
INTEGRITY_GAP_REASONS = frozenset(
    {"decode_error", "corrupt_frame", "timestamp_jump", "stream_ended_early"}
)


@dataclass
class ContinuityMonitor:
    """Képkockánként frissülő folytonosság-figyelő.

    Attributes:
        jump_factor: CFR szakaszban ennyiszeres képkockaköz már ugrásnak számít.
        cfr_tolerance: Az egyenletesség relatív tűréshatára (pl. MKV 1 ms-os
            időalapjánál a 33/34 ms váltakozás egyenletesnek számít).
        min_deltas: Ennyi egyenletes köz után tekintjük a streamet CFR-nek.
        gaps: A rögzített integritási gapek.
    """

    jump_factor: float = 3.0
    cfr_tolerance: float = 0.1
    min_deltas: int = 5
    gaps: list[Gap] = field(default_factory=list)
    _last_good_us: int | None = None
    _prev_us: int | None = None
    _corrupt_start_us: int | None = None
    _in_corrupt_run: bool = False
    _typical_delta: int | None = None
    _uniform_count: int = 0
    _cfr: bool = True

    def frame(self, position_us: int | None, corrupt: bool, new_issues: str | None) -> bool:
        """Feldolgoz egy képkockát.

        Args:
            position_us: A képkocka ideje, vagy ``None``.
            corrupt: A dekóder sérültnek jelölte-e.
            new_issues: Az előző képkocka óta jelzett dekóderhibák rövid
                leírása, vagy ``None``.

        Returns:
            Igaz, ha a folytonosság megszakadt (a hívó ekkor a tartalmi
            mozgáskövetést is újraindítja).
        """
        broken = False
        if new_issues:
            self.gaps.append(Gap("decode_error", self._last_good_us, position_us,
                                 f"issues={new_issues}"))
            broken = True

        if corrupt:
            if not self._in_corrupt_run:
                self._in_corrupt_run = True
                self._corrupt_start_us = self._last_good_us
            broken = True
        elif self._in_corrupt_run:
            self.gaps.append(Gap("corrupt_frame", self._corrupt_start_us, position_us,
                                 "decoder_flagged_corrupt"))
            self._in_corrupt_run = False
            broken = True

        if self._check_timestamp(position_us):
            broken = True

        if position_us is not None:
            self._prev_us = position_us
            if not corrupt:
                self._last_good_us = position_us
        return broken

    def _check_timestamp(self, position_us: int | None) -> bool:
        """CFR szakaszban a hirtelen időbélyeg-ugrás felismerése."""
        if position_us is None or self._prev_us is None:
            return False
        delta = position_us - self._prev_us
        if delta <= 0:
            return False
        typical = self._typical_delta
        if typical is None:
            self._typical_delta = delta
            self._uniform_count = 1
            return False
        if (self._cfr and self._uniform_count >= self.min_deltas
                and delta > self.jump_factor * typical):
            self.gaps.append(Gap("timestamp_jump", self._prev_us, position_us,
                                 f"delta_us={delta};typical_us={typical}"))
            # Az ugrás nem módosítja a megszokott közt.
            return True
        if abs(delta - typical) <= self.cfr_tolerance * typical:
            self._uniform_count += 1
        else:
            # Egyenetlen köz: VFR felvétel, időbélyeg-ugrást innentől nem jelzünk.
            self._cfr = False
        return False

    def finish(
        self, declared_end_us: int | None, tolerance_us: int, trailing_issues: str | None
    ) -> None:
        """Lezárja a figyelést: nyitott sérült szakasz, záró hibák, csonkolás.

        Args:
            declared_end_us: A konténer szerinti vég, vagy ``None``.
            tolerance_us: A csonkolás-felismerés tűréshatára.
            trailing_issues: Az utolsó képkocka után jelzett dekóderhibák.
        """
        if self._in_corrupt_run:
            self.gaps.append(Gap("corrupt_frame", self._corrupt_start_us, self._prev_us,
                                 "decoder_flagged_corrupt;until_end"))
            self._in_corrupt_run = False
        if trailing_issues:
            self.gaps.append(Gap("decode_error", self._last_good_us, None,
                                 f"issues={trailing_issues}"))
        last = self._prev_us
        if (declared_end_us is not None and last is not None
                and declared_end_us - last > tolerance_us):
            self.gaps.append(Gap("stream_ended_early", last, declared_end_us,
                                 f"declared_end_us={declared_end_us}"))


def merge_gaps(gaps: list[Gap]) -> list[Gap]:
    """Időrendbe teszi, és összevonja az átfedő, azonos okú gapeket.

    Ugyanaz a hiány a tartalmi (selector) és a dekódolási (monitor) oldalon
    is megjelenhet kissé eltérő határokkal; a vizsgálónak egyetlen,
    összefüggő intervallum informatívabb. Eltérő okú gapek sosem vonódnak össze.

    Args:
        gaps: A gapek tetszőleges sorrendben.

    Returns:
        Az összevont, kezdőidő szerint rendezett lista (ismeretlen kezdet elöl).
    """
    ordered = sorted(gaps, key=lambda g: (g.start_us if g.start_us is not None else -1, g.reason))
    merged: list[Gap] = []
    for gap in ordered:
        for i, existing in enumerate(merged):
            if existing.reason != gap.reason:
                continue
            if None in (existing.start_us, existing.end_us, gap.start_us, gap.end_us):
                continue
            assert existing.start_us is not None and existing.end_us is not None  # noqa: S101
            assert gap.start_us is not None and gap.end_us is not None  # noqa: S101
            if gap.start_us <= existing.end_us and existing.start_us <= gap.end_us:
                merged[i] = Gap(gap.reason, min(existing.start_us, gap.start_us),
                                max(existing.end_us, gap.end_us),
                                f"{existing.uncertainty}|{gap.uncertainty}")
                break
        else:
            merged.append(gap)
    return merged
