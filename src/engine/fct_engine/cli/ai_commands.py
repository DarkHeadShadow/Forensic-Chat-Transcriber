"""Az M10 CLI parancsok kezelői: ``ai status|suggest|list|accept|reject``.

Cél:
    Az opcionális AI OCR (MiniCPM-OCR a helyi Ollamán) kifejezett,
    vizsgáló által indított használata. Az AI semmilyen más parancsból nem
    indul el; használata nélkül a program teljes funkcionalitású (plan.md 14.).

Kimenet:
    Emberi olvasásra szánt magyar szöveg, vagy ``--json`` esetén pontosan egy
    JSON objektum. Az ``ai list`` a javaslatok szövegét kiírja (ez a célja); a
    többi parancs csak azonosítókat, lenyomatokat és számokat ír.

Kilépési kódok:
    0 siker; 2 hibás paraméter; 3 érvénytelen bemenet (pl. nem helyi végpont,
    hiányzó modell, már elbírált javaslat); 4 a helyi AI-futtató nem érhető el;
    130 megszakítás (a már elkészült javaslatok megmaradnak).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fct_engine.ai import suggestions
from fct_engine.ai.minicpm import PROMPT_VERSION, AiSettings, MiniCpmOcrEngine, prompt_sha256
from fct_engine.cli.commands import emit_json, resolve_examiner
from fct_engine.cli.exit_codes import ExitCode
from fct_engine.cli.review_commands import _text_arg
from fct_engine.storage.case import open_case


def _engine(args: argparse.Namespace) -> MiniCpmOcrEngine:
    """Az adapter a kapcsolók alapján (a végpont loopback-ellenőrzése az első hívásnál)."""
    return MiniCpmOcrEngine(AiSettings(endpoint=args.endpoint, model=args.model,
                                       timeout_s=args.timeout, max_tokens=args.max_tokens))


def cmd_ai(args: argparse.Namespace) -> ExitCode:
    """``ai <művelet>``: az AI-javaslatok kezelése.

    Args:
        args: Feldolgozott argumentumok (a művelet az ``ai_command`` mezőben).

    Returns:
        :attr:`ExitCode.SUCCESS` vagy :attr:`ExitCode.CANCELLED`; hibánál
        ``FctError`` dobódik (a CLI határán lesz kilépési kód).
    """
    op = args.ai_command
    if op == "status":
        info = _engine(args).info()
        data: dict[str, object] = {
            "schema": "fct.ai_status/1", "engine": info.engine, "runtime": info.version,
            "model": args.model, "model_digest": info.models[args.model],
            "prompt_version": PROMPT_VERSION, "prompt_sha256": prompt_sha256()}
        if args.json:
            emit_json(data)
        else:
            print(f"AI-futtató: {info.version} · modell: {args.model}\n"
                  f"Lenyomat: {info.models[args.model]}\nPrompt: {PROMPT_VERSION}")
        return ExitCode.SUCCESS

    examiner = resolve_examiner(args.examiner)
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        if op == "suggest":
            def progress(done: int, total: int) -> None:
                """Haladás a stderr-re (chat tartalom nélkül)."""
                if not args.json:
                    print(f"\r{done}/{total}", end="", flush=True, file=sys.stderr)

            try:
                run = suggestions.generate_suggestions(
                    case, _engine(args), examiner=examiner, evidence_id=args.evidence_id,
                    message_ids=args.message_id, progress=progress)
            except KeyboardInterrupt:
                print("\nMegszakítva; a kész javaslatok megmaradtak.")
                return ExitCode.CANCELLED
            if args.json:
                emit_json({"schema": "fct.ai_suggest/1", **run.to_dict()})
            else:
                print(f"\nFutás: {run.run_id}\nJavaslat: {run.created} (eltérő: {run.different}, "
                      f"gyanújelzéses: {run.flagged}, hibás: {run.errors}, "
                      f"kihagyva: {run.skipped})\nModell: {run.model} ({run.model_digest})")
            return ExitCode.SUCCESS
        if op == "list":
            rows = suggestions.list_suggestions(case, message_id=args.message_id,
                                                evidence_id=args.evidence_id,
                                                status=args.status)
            if args.json:
                emit_json({"schema": "fct.ai_list/1", "suggestions": rows})
            else:
                for r in rows:
                    text = str(r["text"] or "").replace("\n", " ⏎ ")
                    flags = ",".join(r["flags"])  # type: ignore[arg-type]
                    print(f"{r['suggestion_id']} <{r['decision']}> {r['message_id']} "
                          f"{r['comparison']} {flags}\n    {text}")
                print(f"Összesen: {len(rows)} javaslat")
            return ExitCode.SUCCESS
        if op == "accept":
            result = suggestions.accept_suggestion(
                case, args.suggestion_id, expected_revision=args.expected_revision,
                reason=args.reason, examiner=examiner,
                text=_text_arg(args.text, args.text_file))
        else:
            result = suggestions.reject_suggestion(case, args.suggestion_id,
                                                   reason=args.reason, examiner=examiner)
        if args.json:
            emit_json({"schema": f"fct.ai_{op}/1", **result})
        else:
            print(f"Rögzítve: {op} · javaslat {result['suggestion_id']} · "
                  f"döntés {result['decision_id']}")
        return ExitCode.SUCCESS
