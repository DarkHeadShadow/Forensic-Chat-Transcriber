"""Az M1 CLI parancsok kezelői: ``case init``, ``ingest``, ``verify``.

Cél:
    Vékony réteg az argumentumok és a szolgáltatások (``storage.case``,
    ``evidence.ingest``, ``evidence.verify``) között.

Kimenet:
    Emberi olvasásra szánt magyar szöveg a stdout-ra, vagy ``--json``
    esetén pontosan egy JSON objektum. Hibánál a magyar üzenet a stderr-re
    kerül, ``--json`` esetén a strukturált hiba a stdout-ra is (hogy a gépi
    hívó mindig egyetlen JSON-t kapjon).

Korlátozások:
    A kezelők nem tartalmaznak üzleti logikát, és nem írnak chat tartalmat
    a kimenetre.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from fct_engine.cli.exit_codes import ExitCode
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.evidence.verify import verify_case
from fct_engine.storage.case import init_case, open_case


def resolve_examiner(value: str | None) -> str:
    """Meghatározza a vizsgáló azonosítóját.

    Args:
        value: A ``--examiner`` paraméter értéke, vagy ``None``.

    Returns:
        A megadott érték, ennek hiányában az operációs rendszer
        felhasználóneve. Az auditban így mindig van azonosítható szereplő.
    """
    return value.strip() if value and value.strip() else getpass.getuser()


def emit_json(data: dict[str, object]) -> None:
    """Egyetlen JSON objektumot ír a stdout-ra (UTF-8, ékezetek escape nélkül).

    Args:
        data: A kiírandó, JSON-szerializálható szótár.
    """
    sys.stdout.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def cmd_case_init(args: argparse.Namespace) -> ExitCode:
    """``case init``: új ügy létrehozása.

    Args:
        args: Feldolgozott argumentumok (``case_dir``, ``name``, ``examiner``, ``json``).

    Returns:
        :attr:`ExitCode.SUCCESS`. Hiba esetén ``FctError`` dobódik, amelyet a
        hívó fordít kilépési kóddá.
    """
    examiner = resolve_examiner(args.examiner)
    with init_case(Path(args.case_dir), examiner=examiner, name=args.name) as case:
        if args.json:
            emit_json(
                {"schema": "fct.case_init/1", "case_id": case.case_id, "case_dir": str(case.root)}
            )
        else:
            print(f"Ügy létrehozva: {case.case_id}\nMappa: {case.root}")
    return ExitCode.SUCCESS


def cmd_ingest(args: argparse.Namespace) -> ExitCode:
    """``ingest``: forrásfájl felvétele bizonyítékként.

    Args:
        args: Feldolgozott argumentumok (``case_dir``, ``input``, ``sha512``,
            ``examiner``, ``json``).

    Returns:
        :attr:`ExitCode.SUCCESS` új és duplikált import esetén is (az import
        idempotens; a ``duplicate`` mező jelzi a különbséget).
    """
    examiner = resolve_examiner(args.examiner)
    # Az ffprobe meglétét az ügy megnyitása előtt ellenőrizzük, hogy
    # hiányzó eszköz miatt ne maradjon félbe semmi.
    prober = default_prober()
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        result = ingest_file(
            case, Path(args.input), examiner=examiner, prober=prober, with_sha512=args.sha512
        )
    if args.json:
        emit_json(result.to_dict())
    else:
        label = "Már szerepel az ügyben (duplikátum)" if result.duplicate else "Importálva"
        print(
            f"{label}: {result.evidence_id}\n"
            f"SHA-256: {result.sha256}\n"
            f"Méret: {result.size_bytes} bájt\n"
            f"Munkapéldány: {result.stored_relpath}"
        )
    return ExitCode.SUCCESS


def cmd_verify(args: argparse.Namespace) -> ExitCode:
    """``verify``: az ügy integritás-ellenőrzése.

    Args:
        args: Feldolgozott argumentumok (``case_dir``, ``check_source``,
            ``examiner``, ``json``).

    Returns:
        :attr:`ExitCode.SUCCESS`, ha minden ép; különben
        :attr:`ExitCode.INPUT_OR_INTEGRITY_ERROR` (3).
    """
    examiner = resolve_examiner(args.examiner)
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        report = verify_case(case, examiner=examiner, check_source=args.check_source)
    if args.json:
        emit_json(report.to_dict())
    else:
        chain = report.audit_chain
        chain_text = (
            f"ép ({chain.event_count} esemény)"
            if chain.ok
            else f"SÉRÜLT a(z) {chain.first_broken_seq}. eseménynél ({chain.reason})"
        )
        print(f"Audit lánc: {chain_text}")
        for check in report.checks:
            line = f"[{check.status}] {check.evidence_id} {check.stored_relpath}"
            if check.source_status != "NOT_CHECKED":
                line += f" | eredeti forrás: {check.source_status}"
            print(line)
        print("Összegzés: " + ("minden ellenőrzés sikeres" if report.ok else "INTEGRITÁSI HIBA"))
    return ExitCode.SUCCESS if report.ok else ExitCode.INPUT_OR_INTEGRITY_ERROR
