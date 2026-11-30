"""Adaptív képkocka-kiválasztó állapotgép és lefedettségi hiány (gap) jelölés.

Cél:
    A plan.md 6.2 szakasza: minden dekódolt képkocka olcsó előszűrése, és
    azok kiválasztása, amelyek új információt hoznak, miközben a szomszédos
    kiválasztások átfedik egymást. Ahol ez nem biztosítható (homály, túl
    gyors görgetés, sérült képkocka), ott lefedettségi hiányt rögzítünk.

Működés képkockánként:
    1. Metrikák: bélyegkép, élesség, különbség az előző képkockához.
    2. Mozgáskövetés: az előző → aktuális kis eltolást fázis-korrelációval
       becsüljük, és az utolsó kiválasztás óta *összegezzük*. Így fél képnél
       nagyobb elmozdulás is pontosan mérhető (a közvetlen becslés ott
       periodikus álnév miatt bizonytalan). Ha a lánc megszakad (vágás,
       túl nagy ugrás), a közvetlen becslésre esünk vissza.
    3. Döntés:
       - ``first_frame``: az első éles képkocka;
       - ``scene_cut``: hirtelen, eltolással nem magyarázható változás
         eltérő megjelenéssel (más felület / téma) – nem gap;
       - ``discontinuity``: hirtelen, eltolással nem magyarázható változás
         hasonló megjelenéssel (jellemzően túl gyors görgetés) – gap;
       - ``scroll``: mozgás közben az átfedés a célérték alá csökkent;
       - ``scroll_settled``: a görgetés megállt, a megállt kép éles;
       - ``content_change``: nyugalmi állapotban új tartalom (≤ 2 kép/s) –
         nagy kiterjedésű, vagy kicsi, de helyileg erős változás (reakció,
         időbélyeg, kézbesítési jelzés; cellánkénti mérés).
    4. Ha kiválasztás kellene, de a képkocka homályos vagy sérült, a kérés
       függőben marad a következő alkalmas képkockáig.
    5. Kiválasztáskor, ha az átfedés az utolsó kiválasztottal a minimum
       alatt van, gap keletkezik (ok: ``blur``, ``corrupt_frame`` vagy
       ``fast_motion``), az érintett videóintervallummal.

Korlátozások:
    - A modell függőleges/vízszintes eltolást feltételez (chat görgetés);
      nagyítás, forgatás és animáció vágásnak vagy változásnak minősülhet.
    - Ismeretlen PTS-ű képkockánál az időalapú korlát (2 kép/s) nem
      alkalmazható; ilyenkor a változás alapján döntünk, és a gap
      intervalluma ``None`` határú lehet.
    - A selector nem tárol teljes képet: csak két bélyegképet tart memóriában
      (előző és utolsó kiválasztott), így a memóriaigény nem nő a videó
      hosszával (plan.md 9. szakasz, M2 elfogadás).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fct_engine.selection.config import SelectionConfig
from fct_engine.selection.metrics import (
    BgrImage,
    Thumb,
    estimate_overlap,
    histogram_correlation,
    local_max_diff,
    make_thumb,
    mean_abs_diff,
    sharpness,
    to_gray,
)


@dataclass(frozen=True)
class FrameDecision:
    """Egy képkockára hozott döntés.

    Attributes:
        selected: Kiválasztottuk-e mentésre.
        reason: A kiválasztás oka (csak ``selected`` esetén).
        sharpness: Az élességi pontszám.
        overlap: Becsült átfedés az utoljára kiválasztottal (0–1), vagy
            ``None``, ha még nem volt kiválasztás.
    """

    selected: bool
    reason: str | None
    sharpness: float
    overlap: float | None


@dataclass(frozen=True)
class Gap:
    """Lefedettségi hiány.

    Attributes:
        reason: ``blur``, ``corrupt_frame``, ``fast_motion``, ``decode_error``
            vagy ``stream_ended_early``.
        start_us: Az intervallum kezdete (az utolsó hiteles képkocka ideje)
            mikroszekundumban, vagy ``None``, ha ismeretlen.
        end_us: Az intervallum vége, vagy ``None``, ha ismeretlen.
        uncertainty: Rövid, géppel is olvasható magyarázat (pl. átfedés értéke).
    """

    reason: str
    start_us: int | None
    end_us: int | None
    uncertainty: str


@dataclass
class _Selected:
    """Az utoljára kiválasztott képkocka összehasonlításhoz szükséges adatai."""

    thumb: Thumb
    position_us: int | None


@dataclass(frozen=True)
class _Tail:
    """A legutóbbi, ki nem választott képkocka összehasonlító adatai."""

    thumb: Thumb
    position_us: int | None
    overlap: float | None
    has_new_info: bool
    usable: bool
    corrupt: bool


@dataclass
class FrameSelector:
    """Állapottartó képkocka-kiválasztó.

    Használat: minden dekódolt képkockára :meth:`observe`, a végén
    :meth:`finish`; a hiányok a :attr:`gaps` listában gyűlnek.

    Attributes:
        config: A küszöbértékek.
        gaps: Az eddig rögzített lefedettségi hiányok, időrendben.
    """

    config: SelectionConfig
    gaps: list[Gap] = field(default_factory=list)
    _prev_thumb: Thumb | None = None
    _prev_moving: bool = False
    _last: _Selected | None = None
    _cum_dx: float = 0.0
    _cum_dy: float = 0.0
    _cum_valid: bool = True
    _pending_reason: str | None = None
    _skipped_blur: int = 0
    _skipped_corrupt: int = 0
    _first_position_us: int | None = None
    _last_position_us: int | None = None
    _tail: _Tail | None = None
    _prev_corrupt: bool = False

    def observe(
        self, image: BgrImage, position_us: int | None, *, corrupt: bool = False
    ) -> FrameDecision:
        """Feldolgoz egy dekódolt képkockát, és dönt a kiválasztásáról.

        Args:
            image: Az orientált BGR képkocka. A függvény nem tartja meg.
            position_us: A képkocka videóbeli ideje, vagy ``None`` (hiányzó PTS).
            corrupt: A dekóder sérültnek jelölte-e a képkockát. Sérült
                képkocka soha nem választható ki, mert a tartalma nem hiteles.

        Returns:
            A döntés.
        """
        cfg = self.config
        gray = to_gray(image)
        # Vizsgálati sáv (ROI): a nem görgő fejléc / beviteli sáv nélkül az
        # elmozdulás és az átfedés a ténylegesen görgő területhez mérhető.
        height = gray.shape[0]
        top = int(height * cfg.roi_top_frac)
        bottom = height - int(height * cfg.roi_bottom_frac)
        gray = gray[top:bottom]
        thumb = make_thumb(gray, cfg.thumb_width)
        score = sharpness(gray, cfg.sharpness_width)
        usable = score >= cfg.min_sharpness and not corrupt
        if self._first_position_us is None:
            self._first_position_us = position_us

        # --- Mozgás az előző képkockához képest -------------------------------
        diff_prev = 0.0
        is_cut = False
        is_jump = False
        # „Mozgás” csak valódi, hitelesen mért elmozdulás (görgetés). A helyben
        # változó tartalom (gépelésjelző, beágyazott videó) NEM mozgás, hanem
        # tartalomváltozás – különben ilyen szakaszban semmi nem kerülne
        # kiválasztásra.
        moving = False
        if self._prev_thumb is not None:
            diff_prev = mean_abs_diff(self._prev_thumb, thumb)
            if diff_prev > cfg.motion_threshold / 2:
                step = estimate_overlap(self._prev_thumb, thumb, cfg.max_residual,
                                        cfg.motion_flatten_delta)
                if step.reliable:
                    self._cum_dx += step.dx
                    self._cum_dy += step.dy
                    moving = (
                        diff_prev > cfg.motion_threshold
                        and abs(step.dx) + abs(step.dy) >= cfg.min_shift_px
                    )
                else:
                    # A lánc megszakadt: az összegzett eltolás innentől
                    # nem hiteles. Nagy, eltolással nem magyarázható ugrás:
                    # - eltérő megjelenés (hisztogram) → valódi vágás;
                    # - hasonló megjelenés → valószínűleg túl gyors görgetés
                    #   ugyanazon a felületen: folytonossági szakadás, amely
                    #   a kiválasztáskor gapet eredményez. Kétes esetben ez a
                    #   konzervatív irány: inkább jelzünk hiányt.
                    self._cum_valid = False
                    if diff_prev > cfg.cut_threshold:
                        # Sérült (hibaelrejtéses) szomszéd mellett a hisztogram
                        # nem hiteles: ilyenkor sosem minősítünk vágásnak.
                        same_look = (
                            self._prev_corrupt
                            or corrupt
                            or histogram_correlation(self._prev_thumb, thumb)
                            >= cfg.cut_hist_correlation
                        )
                        is_cut = not same_look
                        is_jump = same_look

        overlap: float | None = None
        diff_sel = 0.0
        if self._last is not None:
            diff_sel = mean_abs_diff(self._last.thumb, thumb)
            local_sel = local_max_diff(self._last.thumb, thumb, cfg.local_cell)
            overlap = self._overlap_with_last(thumb)
        else:
            local_sel = 0.0
        # Új információ az utolsó kiválasztotthoz képest: vagy nagy, teljes
        # képre kiterjedő változás, vagy kicsi, de helyileg erős változás
        # (reakció, időbélyeg) – a globális átlag az utóbbira vak.
        local_change = local_sel > cfg.local_change_threshold
        content_changed = diff_sel > cfg.content_change_threshold or local_change

        # --- Kell-e új kiválasztás? -------------------------------------------
        reason: str | None = None
        if self._last is None:
            reason = "first_frame"
        elif is_cut:
            reason = "scene_cut"
        elif is_jump:
            reason = "discontinuity"
        elif self._pending_reason is not None:
            # Korábban kiválasztás kellett volna, de nem volt alkalmas kép.
            reason = self._pending_reason
        elif moving:
            if overlap is not None and overlap <= cfg.target_overlap:
                reason = "scroll"
        elif self._prev_moving and (diff_sel > cfg.settle_min_change or local_change):
            reason = "scroll_settled"
        elif content_changed and self._interval_ok(position_us):
            reason = "content_change"

        selected = False
        if reason is not None:
            if usable:
                self._select(reason, thumb, position_us, overlap)
                selected = True
            else:
                # Függő kérés: az első alkalmas képkockánál teljesül. A vágás
                # függőben is vágás marad, hogy a gap-ellenőrzés kimaradjon.
                if self._pending_reason != "scene_cut":
                    self._pending_reason = reason
                if corrupt:
                    self._skipped_corrupt += 1
                else:
                    self._skipped_blur += 1

        # A legutóbbi, *nem* kiválasztott képkocka jellemzői: ha a felvétel
        # itt ér véget (pl. görgetés közben), a finish() eldönti, hogy új
        # információt hordoz-e, és ki kell-e még választani.
        has_new_info = diff_sel > cfg.settle_min_change or local_change
        self._tail = None if selected else _Tail(thumb, position_us, overlap, has_new_info,
                                                 usable, corrupt)
        self._prev_thumb = thumb
        self._prev_moving = moving
        self._prev_corrupt = corrupt
        if position_us is not None:
            self._last_position_us = position_us
        return FrameDecision(selected, reason if selected else None, score, overlap)

    def _overlap_with_last(self, thumb: Thumb) -> float:
        """Átfedés az utoljára kiválasztott képkockával.

        Elsődlegesen az összegzett lépésenkénti eltolásból számol (pontos fél
        képnél nagyobb görgetésnél is); megszakadt lánc esetén közvetlen
        becslés, amely bizonytalanság esetén 0-t ad (konzervatív).
        """
        assert self._last is not None  # noqa: S101 - belső invariáns, a hívó ellenőrzi
        h, w = int(thumb.shape[0]), int(thumb.shape[1])
        if self._cum_valid and thumb.shape == self._last.thumb.shape:
            return max(0.0, 1.0 - abs(self._cum_dy) / h) * max(0.0, 1.0 - abs(self._cum_dx) / w)
        return float(estimate_overlap(self._last.thumb, thumb, self.config.max_residual,
                                      self.config.motion_flatten_delta).overlap)

    def _interval_ok(self, position_us: int | None) -> bool:
        """Nyugalmi állapotban letelt-e a minimális idő (≤ 2 kép/s) a legutóbbi óta."""
        if self._last is None or position_us is None or self._last.position_us is None:
            return True
        elapsed = position_us - self._last.position_us
        return elapsed >= self.config.static_min_interval_ms * 1000

    def _select(
        self, reason: str, thumb: Thumb, position_us: int | None, overlap: float | None
    ) -> None:
        """Rögzíti a kiválasztást, és szükség esetén gapet jelöl."""
        cfg = self.config
        if self._last is not None and reason != "scene_cut":
            if overlap is not None and overlap < cfg.min_overlap:
                if self._skipped_corrupt:
                    gap_reason = "corrupt_frame"
                elif self._skipped_blur:
                    gap_reason = "blur"
                else:
                    gap_reason = "fast_motion"
                self._add_gap(
                    gap_reason,
                    self._last.position_us,
                    position_us,
                    f"overlap={overlap:.3f};skipped_blur={self._skipped_blur};"
                    f"skipped_corrupt={self._skipped_corrupt}",
                )
        self._last = _Selected(thumb=thumb, position_us=position_us)
        self._cum_dx = self._cum_dy = 0.0
        self._cum_valid = True
        self._pending_reason = None
        self._skipped_blur = self._skipped_corrupt = 0

    def _add_gap(
        self, reason: str, start_us: int | None, end_us: int | None, uncertainty: str
    ) -> None:
        """Hozzáad egy gapet; az azonos okú, egymáshoz csatlakozót összevonja.

        Folyamatos gyors görgetésnél minden kiválasztás gapet jelezne; ezek
        egyetlen összefüggő intervallumként informatívabbak.
        """
        if self.gaps:
            last = self.gaps[-1]
            if last.reason == reason and last.end_us is not None and last.end_us == start_us:
                self.gaps[-1] = Gap(reason, last.start_us, end_us, last.uncertainty)
                return
        self.gaps.append(Gap(reason, start_us, end_us, uncertainty))

    def add_external_gap(self, gap: Gap) -> None:
        """Külső forrásból (dekóder) származó gapet rögzít.

        Args:
            gap: A rögzítendő hiány.
        """
        self.gaps.append(gap)

    def break_continuity(self) -> None:
        """Jelzi, hogy a képkockák folytonossága megszakadt (pl. dekódolási hiba).

        Az összegzett eltolás ilyenkor nem hiteles, és a következő képkockát
        nem tekintjük az előző folytatásának.
        """
        self._cum_valid = False
        self._prev_thumb = None

    def finish(self) -> str | None:
        """Lezárja a feldolgozást.

        Esetek:
            - Egyáltalán nem volt kiválasztás: a teljes felvétel hiány.
            - Függő kérés maradt (nem akadt alkalmas kép): gap a végéig.
            - Az utolsó képkocka új információt hordoz az utoljára
              kiválasztotthoz képest (pl. a felvétel görgetés közben ér
              véget): ha alkalmas, ``final_frame`` okkal ki kell választani;
              ha nem, gap a végéig.

        Returns:
            ``"final_frame"``, ha a hívónak a legutóbb átadott képkockát még
            mentenie kell; különben ``None``.
        """
        if self._last is None:
            if self._skipped_blur or self._skipped_corrupt:
                reason = "corrupt_frame" if self._skipped_corrupt else "blur"
                self._add_gap(
                    reason, self._first_position_us, self._last_position_us, "no_usable_frame"
                )
            return None
        if self._pending_reason is not None:
            reason = "corrupt_frame" if self._skipped_corrupt else "blur"
            self._add_gap(
                reason,
                self._last.position_us,
                self._last_position_us,
                f"pending={self._pending_reason};skipped_blur={self._skipped_blur};"
                f"skipped_corrupt={self._skipped_corrupt}",
            )
            return None
        tail = self._tail
        if tail is None or not tail.has_new_info:
            return None
        if tail.usable:
            self._select("final_frame", tail.thumb, tail.position_us, tail.overlap)
            return "final_frame"
        self._add_gap(
            "corrupt_frame" if tail.corrupt else "blur",
            self._last.position_us,
            tail.position_us,
            "tail_unusable",
        )
        return None
