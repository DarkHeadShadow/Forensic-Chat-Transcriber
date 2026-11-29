"""A layout-felismerés eredményének adatmodellje és az adapter-szerződés.

Cél:
    Messenger-független leírás arról, mit látunk egy képkockán: fejléc,
    nézetablak, beviteli sáv, buborékok (irány, csonkoltság, alrégiók),
    dátumelválasztók – a plan.md 6.3 szakasza szerint.

Koordináták:
    Minden bbox ``(x, y, szélesség, magasság)`` az eredeti, orientált
    képkocka pixelkoordinátájában (plan.md 5. szakasz).

Korlátozások:
    A modell csak geometriát ír le; szöveget nem tartalmaz (az OCR az M4).
    A ``direction`` a buborék elhelyezkedéséből adódik (kimenő/bejövő), nem
    személyazonosítás (plan.md 2. szakasz).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from fct_engine.selection.metrics import BgrImage

#: Bbox: (x, y, szélesség, magasság) pixelben.
Box = tuple[int, int, int, int]

#: Az üzenet iránya.
Direction = Literal["incoming", "outgoing", "unknown"]

#: A képkocka layout-állapota:
#: ``supported`` – a felület a profilnak megfelel, minden buborék iránya ismert;
#: ``uncertain`` – megfelel, de egyes buborékok iránya bizonytalan;
#: ``unsupported`` – a felület nem felel meg a profilnak (nem hamis pozitív!);
#: ``generic`` – generikus mód: nincs buborékfelismerés, csak a teljes kép.
LayoutStatus = Literal["supported", "uncertain", "unsupported", "generic"]

#: A felület témája.
Theme = Literal["light", "dark", "unknown"]


@dataclass(frozen=True)
class BubbleRegion:
    """Egy felismert üzenetbuborék és alrégiói.

    Attributes:
        bbox: A buborék (a nézetablakra vágva).
        direction: Kimenő / bejövő / ismeretlen.
        partial_top: A buborék teteje a nézetablak felső szélén le van vágva.
        partial_bottom: A buborék alja a nézetablak alsó szélén le van vágva.
        text_lines: A törzsszöveg sorai (idézet, csatolmány, címke, lábléc nélkül).
        quote: Idézett üzenet doboza – NEM önálló üzenet (plan.md 6.3).
        footer: Lábléc (idő, kézbesítési jelzés).
        sender: Feladócímke (csoportban), nyersen; személyazonosítás nélkül.
        reaction: Reakció-jelölés.
        attachment: Képcsatolmány.
        avatar: A buborékhoz tartozó avatar (csoportban).
        fill_bgr: A buborék kitöltőszíne (kiegészítő, nem döntő jel).
    """

    bbox: Box
    direction: Direction
    partial_top: bool = False
    partial_bottom: bool = False
    text_lines: tuple[Box, ...] = ()
    quote: Box | None = None
    footer: Box | None = None
    sender: Box | None = None
    reaction: Box | None = None
    attachment: Box | None = None
    avatar: Box | None = None
    fill_bgr: tuple[int, int, int] | None = None


@dataclass(frozen=True)
class FrameLayout:
    """Egy képkocka layout-elemzésének eredménye.

    Attributes:
        profile: A profil neve (pl. ``"signal-android"``).
        version: Az adapter verziója (auditba és az observationökbe kerül).
        status: Lásd :data:`LayoutStatus`.
        theme: A felismert téma.
        viewport: A görgethető beszélgetés-terület.
        header: Fejléc, ha felismerhető.
        composer: Beviteli sáv, ha felismerhető.
        bubbles: A buborékok, fentről lefelé.
        date_separators: A dátumelválasztók.
        warnings: Gépi figyelmeztetéskódok (pl. ``"header_not_found"``).
    """

    profile: str
    version: str
    status: LayoutStatus
    theme: Theme
    viewport: Box
    header: Box | None = None
    composer: Box | None = None
    bubbles: tuple[BubbleRegion, ...] = ()
    date_separators: tuple[Box, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)


class LayoutAdapter(Protocol):
    """A layout-adapterek közös szerződése."""

    #: Profilnév, amelyhez az adapter tartozik.
    name: str
    #: Az adapter algoritmusának verziója.
    version: str

    def analyze(self, image: BgrImage) -> FrameLayout:
        """Elemzi az orientált képkockát.

        Args:
            image: BGR képkocka (nem módosítható).

        Returns:
            A layout-eredmény; ismeretlen felületnél ``unsupported`` állapot,
            nem kitalált buborékok.
        """
        ...
