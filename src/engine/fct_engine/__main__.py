"""Az ``python -m fct_engine`` parancssori belépési pontja.

Cél:
    A CLI-szerződés (plan.md 7. szakasz) alparancsainak elosztása.

Bemenet:
    Parancssori argumentumok (``sys.argv``).

Kimenet:
    Folyamat kilépési kód a :class:`fct_engine.cli.exit_codes.ExitCode`
    szerint. Gépi (JSON) kimenet a stdout-ra, diagnosztika a stderr-re.

Korlátozások:
    M0-ban csak a ``doctor`` alparancs létezik. Ismeretlen alparancsra az
    argparse 2-es kóddal (hibás paraméter) lép ki, ami egyezik a terv
    kilépési kód táblázatával.
"""

from __future__ import annotations

import io
import sys
from collections.abc import Sequence

from fct_engine.cli.main import run


def _force_utf8_streams() -> None:
    """A stdout/stderr kódolását UTF-8-ra állítja.

    Windows alatt átirányított kimenetnél a Python a rendszer ANSI kódlapját
    használná (pl. cp1252), amelyben a magyar ``ő``/``ű`` nem ábrázolható,
    és ``UnicodeEncodeError`` lépne fel. A terv minden gépi kimenetre és az
    IPC-re UTF-8-at ír elő (plan.md 3. szakasz), ezért itt egységesítünk.
    """
    for stream in (sys.stdout, sys.stderr):
        # Csak valódi szöveges folyamot konfigurálunk át; tesztekben a
        # folyam lehet StringIO, amelynek nincs ``reconfigure`` metódusa.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    """Futtatja a CLI-t, és visszaadja a kilépési kódot.

    Args:
        argv: A program neve nélküli argumentumlista. ``None`` esetén a
            ``sys.argv[1:]`` kerül feldolgozásra.

    Returns:
        A folyamat kilépési kódja (0 = siker; lásd ``ExitCode``).
    """
    _force_utf8_streams()
    return run(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    # A kilépési kódot explicit adjuk tovább, hogy a C# hívó és a CI
    # megbízhatóan kiértékelhesse (plan.md 7. szakasz).
    sys.exit(main())
