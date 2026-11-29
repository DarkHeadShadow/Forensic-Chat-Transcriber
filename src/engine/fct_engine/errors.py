"""Strukturált hibatípusok a teljes motor számára.

Cél:
    Egységes, gépileg feldolgozható hibák (plan.md 1. szakasz: strukturált
    hibák, nincs elrejtett kivétel). Minden hiba hordoz egy stabil, angol
    nyelvű ``code`` azonosítót (gépi feldolgozáshoz), egy magyar
    ``message`` szöveget (embernek) és opcionális ``details`` adatokat.

Felelősség:
    A hibaosztályok a CLI kilépési kódjához is kötődnek, így a CLI határán
    egyetlen helyen fordítható le a hiba kilépési kóddá.

Korlátozások:
    A ``details`` nem tartalmazhat chat szöveget vagy más ügytartalmat,
    mert a hibák a diagnosztikai kimenetre (stderr) is kikerülhetnek.
"""

from __future__ import annotations

from collections.abc import Mapping

from fct_engine.cli.exit_codes import ExitCode


class FctError(Exception):
    """Az összes FCT-specifikus hiba közös őse.

    Attributes:
        exit_code: A CLI kilépési kódja ennél a hibatípusnál.
        code: Stabil, gépi hibaazonosító (pl. ``"input_not_found"``).
        message: Magyar nyelvű, emberi olvasásra szánt leírás.
        details: Kiegészítő, nem érzékeny adatok (pl. elvárt/kapott hash).
    """

    exit_code: ExitCode = ExitCode.PROCESSING_ERROR

    def __init__(
        self, code: str, message: str, details: Mapping[str, object] | None = None
    ) -> None:
        """Létrehozza a hibát.

        Args:
            code: Stabil gépi hibaazonosító.
            message: Magyar nyelvű leírás.
            details: Opcionális, JSON-szerializálható kiegészítő adatok.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, object] = dict(details or {})

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alakot ad a gépi (``--json``) kimenethez.

        Returns:
            ``schema``, ``code``, ``message``, ``exit_code`` és ``details`` kulcsú szótár.
        """
        return {
            "schema": "fct.error/1",
            "code": self.code,
            "message": self.message,
            "exit_code": int(self.exit_code),
            "details": self.details,
        }


class UsageError(FctError):
    """Hibás paraméterezés (kilépési kód: 2)."""

    exit_code = ExitCode.USAGE_ERROR


class InputError(FctError):
    """Elfogadhatatlan bemenet: hiányzó, nem támogatott, sérült fájl (kód: 3)."""

    exit_code = ExitCode.INPUT_OR_INTEGRITY_ERROR


class IntegrityError(FctError):
    """Integritássértés: hash-eltérés, sérült audit lánc, módosult migráció (kód: 3)."""

    exit_code = ExitCode.INPUT_OR_INTEGRITY_ERROR


class ProcessingError(FctError):
    """Belső vagy környezeti feldolgozási hiba, pl. hiányzó ffprobe (kód: 4)."""

    exit_code = ExitCode.PROCESSING_ERROR
