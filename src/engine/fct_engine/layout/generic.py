"""Generikus layout-adapter ismeretlen vagy nem támogatott felülethez.

Cél:
    A plan.md 6.3 szakasza: „ismeretlen UI esetén generic mód és warning”.
    Generikus módban NEM találgatunk buborékokat (az hamis pozitív lenne);
    a teljes képkocka egyetlen nézetablak, a jelzés ``generic`` állapot és
    ``generic_mode`` figyelmeztetés. A későbbi OCR (M4) ilyenkor a teljes
    képet olvashatja, irány és buborékhatár nélkül.
"""

from __future__ import annotations

from fct_engine.layout.model import FrameLayout
from fct_engine.selection.metrics import BgrImage

#: A generikus adapter verziója.
GENERIC_VERSION = "0.1.0"


class GenericAdapter:
    """Buborékfelismerés nélküli, generikus adapter."""

    name = "generic"
    version = GENERIC_VERSION

    def analyze(self, image: BgrImage) -> FrameLayout:
        """A teljes képkockát egyetlen nézetablakként adja vissza.

        Args:
            image: BGR képkocka.

        Returns:
            ``generic`` állapotú eredmény, figyelmeztetéssel.
        """
        h, w = image.shape[:2]
        return FrameLayout(self.name, self.version, "generic", "unknown", (0, 0, w, h),
                           warnings=("generic_mode",))
