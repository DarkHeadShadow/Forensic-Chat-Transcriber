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
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from fct_engine.cli.exit_codes import ExitCode
from fct_engine.evidence.ingest import ingest_file
from fct_engine.evidence.probe import default_prober
from fct_engine.evidence.verify import verify_case
from fct_engine.layout.pipeline import run_layout_job
from fct_engine.ocr.engine import OcrEngine
from fct_engine.ocr.paddle_engine import create_paddle_engine
from fct_engine.ocr.pipeline import run_ocr_job
from fct_engine.ocr.tesseract import create_tesseract_engine
from fct_engine.profile import load_profile
from fct_engine.reconstruction.pipeline import run_reconstruct_job
from fct_engine.storage.case import init_case, open_case
from fct_engine.video.pipeline import run_frame_job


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


def _make_progress_printer() -> Callable[[int, int], None]:
    """Létrehoz egy legfeljebb másodpercenként a stderr-re író haladásjelzőt.

    A haladás a stderr-re kerül, így nem keveredik a stdout gépi (JSON)
    kimenetével (plan.md 7. szakasz).

    Returns:
        (dekódolt, kiválasztott) paraméterű visszahívás.
    """
    last = [0.0]

    def report(decoded: int, selected: int) -> None:
        """Kiírja az állást, ha az előző kiírás óta legalább 1 s telt el."""
        now = time.monotonic()
        if now - last[0] >= 1.0:
            last[0] = now
            print(f"Dekódolva: {decoded} képkocka, kiválasztva: {selected}", file=sys.stderr)

    return report


def cmd_process(args: argparse.Namespace) -> ExitCode:
    """``process``: képkocka-feldolgozás (M2), layout-elemzés (M3) és OCR (M4).

    Args:
        args: Feldolgozott argumentumok (``case_dir``, ``evidence_id``,
        ``profile``, ``device``, ``stream_index``, ``ocr_engine``, ``resume``,
            ``examiner``, ``json``).

    Returns:
        0 hibátlan feldolgozásnál; 5 (részleges eredmény), ha dekódolási
        hiba, sérült képkocka vagy csonkolt stream miatt hiány keletkezett,
        vagy ha egyes képkockák felülete a profilnak nem felelt meg.
    """
    examiner = resolve_examiner(args.examiner)
    profile = load_profile(args.profile)
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        result = run_frame_job(
            case,
            args.evidence_id,
            examiner=examiner,
            config=profile.selection,
            profile=args.profile,
            resume=args.resume,
            stream_index=args.stream_index,
            progress=_make_progress_printer(),
        )
        # M3: layout-lépés a kész képkocka-feladat kimenetén.
        layout = run_layout_job(
            case, args.evidence_id, result.job_id, examiner=examiner, profile=profile,
            resume=args.resume,
        )
        # M4: OCR a layout buborék-alrégióin (a --lang felülírja a profilt).
        settings = profile.ocr
        if args.lang:
            settings = settings.with_languages(args.lang.replace(",", "+"))
        # A parancssori motorválasztás felülírhatja a profilt. Ilyenkor a
        # másik motorhoz tartozó modellrögzítéseket nem szabad tévesen átvinni.
        if args.ocr_engine and args.ocr_engine != settings.engine:
            settings = replace(settings, engine=args.ocr_engine, model_sha256={})
        if settings.engine == "tesseract":
            engine: OcrEngine = create_tesseract_engine(settings.model_sha256)
        else:
            engine = create_paddle_engine(settings.model_sha256)
        ocr = run_ocr_job(case, args.evidence_id, layout.job_id, examiner=examiner,
                          engine=engine, settings=settings, resume=args.resume)
        # M5: rekonstrukció (szegmensek, rendezett üzenetek, források, jelzések).
        recon = run_reconstruct_job(
            case, args.evidence_id, frames_job_id=result.job_id, layout_job_id=layout.job_id,
            ocr_job_id=ocr.job_id, examiner=examiner, resume=args.resume,
        )
    if args.json:
        emit_json({**result.to_dict(), "layout": layout.to_dict(), "ocr": ocr.to_dict(),
                   "reconstruct": recon.to_dict()})
    else:
        decoded = result.frames_decoded if result.frames_decoded is not None else "-"
        print(
            f"Feladat: {result.job_id} ({result.status}"
            f"{', korábbi eredmény újrahasznosítva' if result.reused else ''})\n"
            f"Dekódolt képkockák: {decoded}\n"
            f"Kiválasztott képkockák: {result.frames_selected}\n"
            f"Lefedettségi hiányok: {len(result.gaps)}"
        )
        for gap in result.gaps:
            print(f"  - {gap.reason}: {gap.start_us} – {gap.end_us} µs ({gap.uncertainty})")
        states = ", ".join(f"{k}: {v}" for k, v in sorted(layout.statuses.items())) or "-"
        print(f"Layout ({args.profile}): {layout.status}; képkockák: {states}; "
              f"buborékok: {layout.observations}")
        flags = ", ".join(f"{k}: {v}" for k, v in sorted(ocr.flags.items())) or "-"
        print(f"OCR: {ocr.status}; régiók: {ocr.regions}; kísérletek: {ocr.attempts}; "
              f"jelzések: {flags}; hibák: {ocr.errors}")
        print(f"Rekonstrukció: {recon.status}; szegmensek: {recon.segments}; "
              f"üzenetek: {recon.messages}; ellenőrizendő: {recon.needs_review}")
        carry = recon.carry_over
        if carry and carry.get("previous_job_id"):
            # M6: a korábbi munkaváltozat kézi javításainak átvitele.
            print(f"Kézi javítások átvitele: {carry['carried']} üzenet, ütközés: "
                  f"{carry['conflicts']}, szerkezeti ütközés: {carry['structural_conflicts']}, "
                  f"kézi üzenet: {carry['manual_copied']}, el nem helyezhető: "
                  f"{len(carry['unplaced'])}")  # type: ignore[arg-type]
        if not recon.active:
            print("Megjegyzés: ez a (korábbi) rekonstrukció nem a munkaváltozat; a review és "
                  "az export az aktív rekonstrukción dolgozik.")
    ok = all(s == "SUCCEEDED" for s in (result.status, layout.status, ocr.status,
                                        recon.status))
    return ExitCode.SUCCESS if ok else ExitCode.PARTIAL_RESULT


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
        frames = report.frames
        print(
            f"Mentett képkockák: {frames.checked} ellenőrizve, "
            f"{len(frames.invalid)} hibás/hiányzó"
        )
        print("Összegzés: " + ("minden ellenőrzés sikeres" if report.ok else "INTEGRITÁSI HIBA"))
    return ExitCode.SUCCESS if report.ok else ExitCode.INPUT_OR_INTEGRITY_ERROR
