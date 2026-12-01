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
    M5 rekonstrukció), ``review …``, ``search``, ``export``,
    ``verify-export`` (M6), ``worker`` (M7, a GUI IPC háttérfolyamata),
    ``ai …`` (M10, opcionális, csak kifejezett hívásra).
    A hibákat itt, a CLI határán fordítjuk kilépési kóddá; csak ismert,
    konkrét kivételtípusokat kezelünk (nincs vak ``except Exception``).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections.abc import Callable, Sequence

from fct_engine import __version__
from fct_engine.ai import DEFAULT_ENDPOINT, DEFAULT_MODEL
from fct_engine.cli import commands, doctor, review_commands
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
        help=("Feldolgozási profil: generic, signal-android, whatsapp-android vagy "
              "viber-android (alapértelmezés: generic).")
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

    _add_review(sub)
    _add_search_export(sub)
    _add_ai(sub)

    # M7: a GUI háttérfolyamata (JSON Lines a stdin/stdout-on; ADR 0001).
    p_worker = sub.add_parser("worker", help="IPC worker a grafikus felülethez (JSON Lines).")
    p_worker.add_argument("--case-dir", help="Induláskor megnyitandó ügy.")
    p_worker.add_argument("--examiner", help="Vizsgálóazonosító (alapértelmezés: OS felhasználó).")
    p_worker.add_argument("--heartbeat", type=float, default=5.0,
                          help="Heartbeat gyakorisága másodpercben (0 = nincs).")
    p_worker.set_defaults(handler=commands.cmd_worker)
    return parser


def _add_review(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """A ``review`` alparancsai (plan.md 15. szakasz: a CLI-ben tesztelhető műveletek).

    Args:
        sub: A főparancsok alparser-gyűjteménye.
    """
    p_review = sub.add_parser("review", help="Kézi javítás (review) műveletek.")
    ops = p_review.add_subparsers(dest="review_command", required=True, metavar="MŰVELET")

    def op(name: str, help_text: str, *, message: bool = True,
           revision: bool = True) -> argparse.ArgumentParser:
        """Egy művelet közös kapcsolói (ügy, vizsgáló, üzenet, revízió, indok)."""
        parser = ops.add_parser(name, help=help_text)
        _add_common(parser)
        if message:
            parser.add_argument("--message-id", required=True, help="Az üzenet azonosítója.")
        if revision:
            parser.add_argument("--expected-revision", type=int, required=True,
                                help="A látott revízió (optimistic concurrency).")
        parser.add_argument("--reason", help="Indoklás (a legtöbb műveletnél kötelező).")
        parser.set_defaults(handler=review_commands.cmd_review)
        return parser

    p_list = op("list", "A munkaváltozat üzenetei (szűrhető).", message=False, revision=False)
    p_list.add_argument("--evidence-id", help="Szűrés bizonyítékra.")
    p_list.add_argument("--status", action="append",
                        choices=["unreviewed", "needs_review", "verified", "corrected",
                                 "unreadable", "excluded"], help="Szűrés státuszra (ismételhető).")
    op("history", "Egy üzenet módosítási előzménye.", revision=False)

    p_update = op("update", "Mező javítása (mentés, nem jóváhagyás).")
    p_update.add_argument("--field", required=True,
                          choices=["text", "sender_label", "direction", "timestamp_raw",
                                   "timestamp_normalized", "timestamp_status", "is_partial",
                                   "attachment_note", "status"], help="A javítandó mező.")
    p_update.add_argument("--value", help="Az új érték.")
    p_update.add_argument("--value-file", help="Az új érték UTF-8 fájlból (többsoros szöveg).")
    p_update.add_argument("--unknown", action="store_true",
                          help="A nem igazolható adat ismeretlennek jelölése.")
    p_update.add_argument("--source-observation-id",
                          help="A javítás alapjául szolgáló forrás (normalizált időnél kötelező).")

    op("approve", "Jóváhagyás (verified / corrected).")
    op("exclude", "Téves felismerés kizárása (nem törlés).")

    p_revert = op("revert", "Visszavonás új eseményként.")
    target = p_revert.add_mutually_exclusive_group(required=True)
    target.add_argument("--event-id", help="A visszavonandó review esemény.")
    target.add_argument("--to-original", action="store_true",
                        help="Minden javítható mező vissza a rekonstrukció eredményére.")

    p_merge = op("merge", "Két szomszédos üzenet összevonása.", message=False, revision=False)
    p_merge.add_argument("--message-id", action="append", required=True,
                         help="Az üzenetek (pontosan kettő).")
    p_merge.add_argument("--expected-revision", type=int, action="append", required=True,
                         help="Az üzenetek látott revíziója (azonos sorrendben).")
    p_merge.add_argument("--text", help="Az egyesített szöveg (hiányában a túlélőé marad).")
    p_merge.add_argument("--text-file", help="Az egyesített szöveg UTF-8 fájlból.")

    p_split = op("split", "Téves összevonás szétválasztása.")
    p_split.add_argument("--part", action="append", required=True,
                         help="Egy rész szövege (sorrendben, legalább kettő).")
    p_split.add_argument("--part-sources", action="append",
                         help="A 2., 3. … rész forrásai vesszővel (observation azonosítók).")

    p_reorder = op("reorder", "Sorrend javítása a szegmensen belül.")
    p_reorder.add_argument("--after-message-id", help="Ez után kerül.")
    p_reorder.add_argument("--to-start", action="store_true", help="A szegmens elejére.")

    p_add = op("add", "Hiányzó, forráshoz kötött üzenet felvétele.", message=False,
               revision=False)
    p_add.add_argument("--conversation-id", required=True, help="A szegmens azonosítója.")
    p_add.add_argument("--after-message-id", help="Ez után kerül (hiányában az elejére).")
    p_add.add_argument("--text", help="Az üzenet szövege.")
    p_add.add_argument("--text-file", help="Az üzenet szövege UTF-8 fájlból.")
    p_add.add_argument("--observation-id", help="Forrás: meglévő observation.")
    p_add.add_argument("--frame-id", help="Forrás: képkocka (a --bbox-szal együtt).")
    p_add.add_argument("--bbox", help="Forrás téglalap a képkockán: x,y,szélesség,magasság.")
    p_add.add_argument("--direction", choices=["incoming", "outgoing", "unknown"],
                       default="unknown", help="Irány (alapértelmezés: unknown).")
    p_add.add_argument("--sender-label", help="Látható feladócímke.")
    p_add.add_argument("--timestamp-raw", help="Látható idő/dátum, ahogy megjelent.")


def _add_ai(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Az ``ai`` alparancsai (M10: opcionális AI OCR, elkülönített javaslatokkal).

    Args:
        sub: A főparancsok alparser-gyűjteménye.
    """
    p_ai = sub.add_parser("ai", help="Opcionális AI OCR javaslatok (helyi modell, M10).")
    ops = p_ai.add_subparsers(dest="ai_command", required=True, metavar="MŰVELET")

    def runtime(parser: argparse.ArgumentParser) -> None:
        """A helyi futtató kapcsolói (csak loopback cím fogadható el)."""
        parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT,
                            help=f"Helyi AI-futtató címe (alapértelmezés: {DEFAULT_ENDPOINT}).")
        parser.add_argument("--model", default=DEFAULT_MODEL, help="A futtatón lévő modell.")
        parser.add_argument("--timeout", type=float, default=120.0,
                            help="Kivágásonkénti időkorlát másodpercben.")
        parser.add_argument("--max-tokens", type=int, default=384,
                            help="A kimenet tokenkorlátja.")

    p_status = ops.add_parser("status", help="A helyi futtató és a modell ellenőrzése.")
    _add_common(p_status, case_dir=False)
    runtime(p_status)

    p_suggest = ops.add_parser("suggest", help="Javaslatok készítése (az üzenetek nem változnak).")
    _add_common(p_suggest)
    runtime(p_suggest)
    p_suggest.add_argument("--evidence-id", help="Szűrés bizonyítékra.")
    p_suggest.add_argument("--message-id", action="append", help="Szűrés üzenetre (ismételhető).")

    p_list = ops.add_parser("list", help="A javaslatok és döntési állapotuk.")
    _add_common(p_list)
    p_list.add_argument("--evidence-id", help="Szűrés bizonyítékra.")
    p_list.add_argument("--message-id", help="Szűrés üzenetre.")
    p_list.add_argument("--status", choices=["pending", "accepted", "rejected"],
                        help="Szűrés döntési állapotra.")

    p_accept = ops.add_parser("accept", help="Javaslat átvétele a javított szövegbe (mentés).")
    _add_common(p_accept)
    p_accept.add_argument("--suggestion-id", required=True, help="A javaslat azonosítója.")
    p_accept.add_argument("--expected-revision", type=int, required=True,
                          help="Az üzenet látott revíziója.")
    p_accept.add_argument("--reason", help="Indoklás (kötelező).")
    p_accept.add_argument("--text", help="Szerkesztett szöveg (hiányában a javaslat szövege).")
    p_accept.add_argument("--text-file", help="Szerkesztett szöveg UTF-8 fájlból.")

    p_reject = ops.add_parser("reject", help="Javaslat elutasítása.")
    _add_common(p_reject)
    p_reject.add_argument("--suggestion-id", required=True, help="A javaslat azonosítója.")
    p_reject.add_argument("--reason", help="Indoklás (kötelező).")

    for parser in (p_status, p_suggest, p_list, p_accept, p_reject):
        parser.set_defaults(handler=_cmd_ai)


def _cmd_ai(args: argparse.Namespace) -> ExitCode:
    """Az ``ai`` parancsok lusta betöltéssel (ADR 0004).

    Az AI-modul (és vele a helyi futtató HTTP-kliense) csak AI-parancsnál
    töltődik be; a hagyományos parancsok folyamatában hálózati modul nincs.
    """
    from fct_engine.cli import ai_commands  # noqa: PLC0415 - szándékos lusta import

    return ai_commands.cmd_ai(args)


def _add_search_export(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """A ``search``, ``export`` és ``verify-export`` parancsok.

    Args:
        sub: A főparancsok alparser-gyűjteménye.
    """
    p_search = sub.add_parser("search", help="Teljes szöveges keresés (FTS5).")
    _add_common(p_search)
    p_search.add_argument("--query", required=True, help="Keresett szavak (ÉS kapcsolat).")
    p_search.add_argument("--folded", action="store_true", help="Ékezetfüggetlen keresés.")
    p_search.add_argument("--prefix", action="store_true", help="Előtag-illesztés.")
    p_search.add_argument("--status", action="append", help="Szűrés státuszra (ismételhető).")
    p_search.add_argument("--include-excluded", action="store_true",
                          help="A kizárt üzenetek is.")
    p_search.add_argument("--evidence-id", help="Szűrés bizonyítékra.")
    p_search.add_argument("--limit", type=int, default=200, help="Legfeljebb ennyi találat.")
    p_search.set_defaults(handler=review_commands.cmd_search)

    p_export = sub.add_parser("export", help="Export (JSON/CSV/TXT/HTML) SHA-256 manifesttel.")
    _add_common(p_export)
    p_export.add_argument("--format", required=True, choices=["json", "csv", "txt", "html"],
                          help="Kimeneti formátum.")
    p_export.add_argument("--variant", default="current",
                          choices=["current", "raw", "approved", "comparison"],
                          help="Változat (alapértelmezés: current – státusszal jelölt "
                               "munkaváltozat).")
    p_export.add_argument("--output", help="Kimeneti fájl (nem írható felül).")
    p_export.add_argument("--evidence-id", action="append",
                          help="Csak ez a bizonyíték (ismételhető).")
    p_export.add_argument("--include-excluded", action="store_true",
                          help="A kizárt üzenetek is (jelölve).")
    p_export.add_argument("--with-history", action="store_true",
                          help="A review-előzmények külön fájlban.")
    p_export.add_argument("--csv-bom", action="store_true",
                          help="UTF-8 BOM a CSV elején (Excel-kompatibilitás).")
    p_export.set_defaults(handler=review_commands.cmd_export)

    p_vexp = sub.add_parser("verify-export", help="Export ellenőrzése a manifest alapján.")
    _add_common(p_vexp, case_dir=False)
    p_vexp.add_argument("--manifest", required=True, help="A .manifest.json fájl.")
    p_vexp.add_argument("--case-dir", help="Az ügy (a nyilvántartott lenyomat egyeztetéséhez).")
    p_vexp.set_defaults(handler=review_commands.cmd_verify_export)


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
