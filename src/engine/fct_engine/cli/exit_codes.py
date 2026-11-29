"""Egységes folyamat-kilépési kódok.

Cél:
    A plan.md 7. szakaszában rögzített kilépési kódok egyetlen forrása, hogy a
    CLI, a C# GUI és a CI ugyanazt az értelmezést használja.

Korlátozások:
    A számértékek a külső szerződés részei; módosításuk megtöri a C# oldali
    feldolgozást és a szkripteket, ezért csak verzióváltással és
    dokumentációfrissítéssel változtathatók.
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    """A CLI által visszaadott kilépési kódok (plan.md 7. szakasz)."""

    #: Sikeres futás, minden kötelező lépés teljesült.
    SUCCESS = 0
    #: Hibás vagy hiányzó parancssori paraméter.
    USAGE_ERROR = 2
    #: Bemeneti vagy integritási hiba (pl. hash-eltérés, olvashatatlan forrás).
    INPUT_OR_INTEGRITY_ERROR = 3
    #: Belső feldolgozási hiba.
    PROCESSING_ERROR = 4
    #: Részleges eredmény: a futás lefutott, de nem minden elem sikerült.
    #: A ``doctor`` parancs ezt adja, ha valamely kötelező külső komponens hiányzik.
    PARTIAL_RESULT = 5
    #: Felhasználói megszakítás (Ctrl+C / cancel), a POSIX 128+SIGINT konvenció szerint.
    CANCELLED = 130
