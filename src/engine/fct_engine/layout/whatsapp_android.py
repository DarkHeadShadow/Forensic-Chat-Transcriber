"""WhatsApp Android layout-adapter (világos és sötét téma, álló kép) – M9.

Cél:
    A plan.md 9. szakasza (M9): Viber/WhatsApp adapter, adapterenként külön
    fixture-rel és benchmarkkal; a Signal-regresszió kötelező. Az adapter a
    Signal-adapter (M3) geometriai módszerét használja, a WhatsApp felületének
    eltéréseit konfigurációs kapcsolók írják le (lásd ``SignalLayoutConfig``):

    - **mintás tapéta** („doodle”): a háttér nem egyszínű, hanem vékony
      vonalas minta → ``wallpaper_open_dp``: a vékony vonalakat nyitással
      eltávolítjuk, a tömör felületek (buborék, pirula, fejléc) megmaradnak;
    - **tömör, színes fejléc** → ``header_solid``;
    - **soron belüli lábléc**: az idő és a pipák az utolsó szövegsor végén,
      ha elférnek → ``footer_inline``;
    - **dátum-pirula**: a dátumelválasztó kitöltött, lekerekített sáv →
      ``date_pill``;
    - kisebb sarokkerekítés (≈ 8 dp), „farok” a sorozat első buborékán,
      kis távolság az egymást követő buborékok közt.

Korlátozások (dokumentált):
    - A modell nyilvános képernyőképek alapján közelített, NEM a valódi
      WhatsApp felület pixelpontos mása; valódi felvételen mért pontosság
      nincs (valódi minta hiányában).
    - Fényképes vagy erősen mintás egyedi tapéta: ``unsupported``.
    - Rendszerüzenetek (titkosítási tájékoztató, „olvasatlan üzenetek” sáv),
      hangüzenet, matrica és szavazás nincs modellezve.
"""

from __future__ import annotations

from dataclasses import replace

from fct_engine.layout.signal_android import SignalAndroidAdapter, SignalLayoutConfig

#: Az adapter algoritmusának verziója (az observation rekordokba kerül).
WHATSAPP_ADAPTER_VERSION = "0.1.1"

#: A WhatsApp-felület alapértelmezett küszöbei (a Signal-értékektől eltérők).
#: A profilfájl (profiles/whatsapp/profile.json) minden kulcsot megad; ezek az
#: értékek a profil nélküli (teszt) használatra szolgálnak.
WHATSAPP_DEFAULTS = replace(
    SignalLayoutConfig(),
    wallpaper_open_dp=4.0,
    detach_open_dp=30.0,
    header_solid=True,
    footer_inline=True,
    date_pill=True,
    date_max_h_dp=40.0,
    edge_margin_max_dp=24.0,
    avatar_edge_margin_max_dp=24.0,
    footer_right_dp=20.0,
    reaction_delta=12,
    # A reakció-pirula ≈ 24 dp magas; az egysoros, rövid buborék 0,85-ös
    # betűméretnél is ≈ 29 dp (M9 mérés: az „OK” buborék „reakció méretűnek”
    # minősült és kimaradt).
    reaction_shape_max_h_dp=27.0,
    min_bubble_h_dp=26.0,
    straight_edge_min=0.96,
)


class WhatsAppAndroidAdapter(SignalAndroidAdapter):
    """WhatsApp Android chatképernyő layout-felismerője (lásd a modul leírását)."""

    name = "whatsapp-android"
    version = WHATSAPP_ADAPTER_VERSION

    @classmethod
    def default_config(cls) -> SignalLayoutConfig:
        """A WhatsApp-felület alapértelmezett küszöbei."""
        return WHATSAPP_DEFAULTS
