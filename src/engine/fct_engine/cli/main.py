"""CLI argumentumfeldolgozás és alparancs-elosztás.

Cél:
    A ``python -m fct_engine`` parancssor értelmezése és a megfelelő
    alparancs-kezelő meghívása (plan.md 7. szakasz).

Bemenet:
    Argumentumlista (a programnév nélkül).

Kimenet:
    :class:`ExitCode` értékű egész szám.

Korlátozások:
    Implementált parancsok: ``doctor`` (M0), ``case init``, ``ingest``,
    ``verify`` (M1), ``process`` (M2 képkocka + M3 layout + M4 OCR +
    M5 rekonstrukció). Az ``export`` az M6-ban kerül ide; addig az argparse
    hibás paraméterként (2-es kód) utasítja el.
    A hibákat itt, a CLI határán fordítjuk kilépési kóddá; csak ismert,
    konkrét kivételtípusokat kezelünk (nincs vak ``except Exception``).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Callable, Sequence

from fct_engine import __version__
from fct_engine.cli import commands, doctor
from fct_engine.cli.exit_codes import ExitCode
from fct_engine.errors import FctError, ProcessingError

#: Egy alparancs-kezelő típusa.
Handler = Callable[[argparse.Namespace], ExitCode]


def _add_common(parser: argparse.ArgumentParser, *, case_dir: bool = True) -> None:
    """Hozzáadja a parancsok közös kapcsolóit.

    Args:
        parser: Az alparancs feldolgozója.
        case_dir: Kell-e kötelező ``--case-dir`` kapcsoló.
    """
    if case_dir:
        parser.add_argument("--case-dir", required=True, help="Az ügymappa útvonala.")
    parser.add_argument(
        "--examiner",
        help="Vizsgálóazonosító az audit naplóhoz (alapértelmezés: OS felhasználónév).",
    )
    parser.add_argument("--json", action="store_true", help="Gépi JSON kimenet a stdout-ra.")


def build_parser() -> argparse.ArgumentParser:
    """Felépíti a teljes CLI argumentumfeldolgozót.

    Returns:
        A konfigurált :class:`argparse.ArgumentParser` példány. Mellékhatása
        nincs, így tesztekből is szabadon hívható. Minden alparancs a
        ``handler`` alapértékben kapja meg a kezelőjét.
    """
    parser = argparse.ArgumentParser(
        prog="python -m fct_engine",
        description="FCT – Forensic Chat Transcriber feldolgozómotor (offline).",
    )
    parser.add_argument("--version", action="version", version=f"fct_engine {__version__}")

    # Az alparancs kötelező: argumentum nélküli hívás hibás paraméternek
    # számít (2-es kód), nem csendes „semmit sem csináló” siker.
    sub = parser.add_subparsers(dest="command", required=True, metavar="PARANCS")

    p_doctor = sub.add_parser(
        "doctor", help="A futtatókörnyezet és a külső komponensek ellenőrzése (csak olvas)."
    )
    p_doctor.add_argument("--json", action="store_true", help="Gépi JSON kimenet a stdout-ra.")
    p_doctor.set_defaults(handler=lambda a: doctor.run_doctor(as_json=bool(a.json)))

    p_case = sub.add_parser("case", help="Ügykezelés.")
    case_sub = p_case.add_subparsers(dest="case_command", required=True, metavar="MŰVELET")
    p_init = case_sub.add_parser("init", help="Új ügy létrehozása üres mappában.")
    _add_common(p_init)
    p_init.add_argument("--name", help="Opcionális ügynév.")
    p_init.set_defaults(handler=commands.cmd_case_init)

    p_ingest = sub.add_parser("ingest", help="Forrásfájl felvétele bizonyítékként (read-only).")
    _add_common(p_ingest)
    p_ingest.add_argument("--input", required=True, help="A forrás videó vagy kép.")
    p_ingest.add_argument("--sha512", action="store_true", help="SHA-512 lenyomat számítása is.")
    p_ingest.set_defaults(handler=commands.cmd_ingest)

    p_process = sub.add_parser(
        "process", help="Feldolgozás: képkockák (M2), layout (M3), OCR (M4), rekonstrukció (M5)."
    )
    _add_common(p_process)
    p_process.add_argument("--evidence-id", required=True, help="A feldolgozandó bizonyíték.")
    p_process.add_argument(
        "--profile", default="generic",
        help="Feldolgozási profil: generic vagy signal-android (alapértelmezés: generic)."
    )
    # GPU opt-in későbbi mérföldkő; addig csak a CPU választható (plan.md 3.).
    p_process.add_argument("--device", choices=["cpu"], default="cpu", help="Számítási eszköz.")
    p_process.add_argument("--stream-index", type=int, help="Kifejezetten választott videóstream.")
    p_process.add_argument(
        "--lang", help="OCR-nyelvek (pl. hun,eng); alapértelmezés: a profilé (hun+eng)."
    )
    # A hiányzó kapcsoló a profilban beállított motort használja; a PaddleOCR
    # ugyanúgy hagyományos OCR, külön virtuális környezetből futtatva.
    p_process.add_argument("--ocr-engine", choices=["tesseract", "paddleocr"], default=None,
                           help="OCR-motor felülírása (alapértelmezés: profil).")
    p_process.add_argument(
        "--resume",
        action="store_true",
        help="Befejezetlen (megszakított) korábbi feladat utáni újraindítás.",
    )
    p_process.set_defaults(handler=commands.cmd_process)

    p_verify = sub.add_parser("verify", help="Bizonyítékok és audit lánc integritás-ellenőrzése.")
    _add_common(p_verify)
    p_verify.add_argument(
        "--check-source",
        action="store_true",
        help="Az eredeti forrásfájlokat is újra-hash-eli, ha elérhetők.",
    )
    p_verify.set_defaults(handler=commands.cmd_verify)
    return parser


def _report_error(error: FctError, as_json: bool) -> int:
    """Kiírja a strukturált hibát, és visszaadja a kilépési kódot.

    Args:
        error: A hiba.
        as_json: Gépi kimenet kérése esetén a hiba JSON-ként a stdout-ra is kerül.

    Returns:
        A hibatípushoz tartozó kilépési kód.
    """
    print(f"HIBA [{error.code}]: {error.message}", file=sys.stderr)
    if as_json:
        commands.emit_json(error.to_dict())
    return int(error.exit_code)


def run(argv: Sequence[str]) -> int:
    """Értelmezi az argumentumokat és lefuttatja a kért alparancsot.

    Args:
        argv: A programnév nélküli argumentumlista.

    Returns:
        A kilépési kód egész számként (:class:`ExitCode`). Hibás paraméter
        esetén az argparse ``SystemExit(2)``-t dob; ezt szándékosan nem
        nyeljük el, mert a 2-es kód egyezik a szerződéssel.
    """
    args = build_parser().parse_args(list(argv))
    handler: Handler = args.handler
    as_json = bool(getattr(args, "json", False))
    try:
        return int(handler(args))
    except FctError as error:
        return _report_error(error, as_json)
    except sqlite3.Error as exc:
        # Adatbázis-hiba a szolgáltatási rétegen túl: feldolgozási hiba.
        return _report_error(
            ProcessingError("database_error", "Adatbázis-hiba.", {"error": str(exc)}), as_json
        )
    except OSError as exc:
        # Fájlrendszer-hiba (pl. betelt lemez, hozzáférés megtagadva).
        return _report_error(
            ProcessingError("filesystem_error", "Fájlrendszer-hiba.", {"error": str(exc)}), as_json
        )
    except KeyboardInterrupt:
        # Megszakításnál a szerződés szerinti 130-as kóddal lépünk ki; a
        # tranzakciókat a db.transaction már visszagörgette.
        print("Megszakítva.", file=sys.stderr)
        return int(ExitCode.CANCELLED)
