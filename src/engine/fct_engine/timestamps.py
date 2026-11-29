"""Egységes UTC időbélyeg-előállítás.

Cél:
    Minden rögzített rendszeridő (import, audit, verify) azonos formátumban,
    UTC-ben, mikroszekundumos pontossággal kerüljön tárolásra
    (plan.md 5. szakasz: import UTC, audit UTC).

Korlátozások:
    Ez a *feldolgozás* ideje, nem a chatben látható üzenetidő. A chatben
    látható időt soha nem normalizáljuk ezzel a modullal; annak időzónája
    ismeretlen marad, ha nem látható (plan.md 5. szakasz).
"""

from __future__ import annotations

from datetime import UTC, datetime


def utc_now_iso() -> str:
    """Visszaadja az aktuális UTC időt ISO 8601 formában, ``Z`` utótaggal.

    Returns:
        Például ``"2026-11-29T19:05:12.123456Z"``. A rögzített hosszúságú,
        mikroszekundumos alak lexikografikusan is helyesen rendezhető.
    """
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
