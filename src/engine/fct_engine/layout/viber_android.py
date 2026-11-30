"""Viber Android layout-adapter (világos és sötét téma, álló kép) – M9.

Cél:
    A plan.md 9. szakasza (M9): Viber/WhatsApp adapter, adapterenként külön
    fixture-rel és benchmarkkal; a Signal-regresszió kötelező. Az adapter a
    Signal-adapter (M3) geometriai módszerét használja; a Viber felületének
    eltérései (lásd ``SignalLayoutConfig``):

    - **külső lábléc**: az idő (kimenőnél a kézbesítési jelzéssel) a buborékon
      KÍVÜL, a túloldali szabad sávban, a buborék aljához igazítva áll →
      ``footer_outside``. A forráskapcsolat miatt az observation befoglalója
      a buborékot és a mellette álló időt együtt tartalmazza;
    - **dátum-pirula** → ``date_pill``;
    - alacsony kontrasztú bejövő buborék világos témában → kisebb
      ``bg_delta``;
    - reakció nincs modellezve (a Viber a reakciót másként jelzi; valódi minta
      nélkül nem kalibrálható).

Korlátozások (dokumentált):
    - A modell nyilvános képernyőképek alapján közelített, NEM a valódi Viber
      felület pixelpontos mása; valódi felvételen mért pontosság nincs.
    - Egyedi háttérkép (tapéta), matrica, hangüzenet, közösségi (Community)
      nézet nem támogatott.
"""

from __future__ import annotations

from dataclasses import replace

from fct_engine.layout.signal_android import SignalAndroidAdapter, SignalLayoutConfig

#: Az adapter algoritmusának verziója (az observation rekordokba kerül).
VIBER_ADAPTER_VERSION = "0.1.0"

#: A Viber-felület alapértelmezett küszöbei (a Signal-értékektől eltérők).
VIBER_DEFAULTS = replace(
    SignalLayoutConfig(),
    bg_delta=9,
    footer_outside=True,
    date_pill=True,
    date_max_h_dp=40.0,
    # Reakció nincs modellezve: a „reakció méretű” kizárás az egysoros, rövid
    # buborékot (≈ 33 × 50 dp) is elvetné (M9 mérés), ezért kikapcsoljuk.
    reaction_max_h_dp=0.0,
    reaction_max_w_dp=0.0,
    # A lábléc a buborékon kívül áll, így a rövid szövegű buborék keskeny
    # lehet („Ja” 0,85-ös betűvel ≈ 31 dp – M9 mérés).
    min_bubble_w_dp=24.0,
    # A nézetablak szélén levágott avatar-félkör (≤ 28 dp) ne legyen „csonkolt
    # buborék” (M9 benchmark: a plusz elem miatt két darab rossz helyre került).
    min_partial_w_dp=40.0,
)


class ViberAndroidAdapter(SignalAndroidAdapter):
    """Viber Android chatképernyő layout-felismerője (lásd a modul leírását)."""

    name = "viber-android"
    version = VIBER_ADAPTER_VERSION

    @classmethod
    def default_config(cls) -> SignalLayoutConfig:
        """A Viber-felület alapértelmezett küszöbei."""
        return VIBER_DEFAULTS
