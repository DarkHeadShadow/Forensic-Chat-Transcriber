"""Az M6 CLI parancsok kezelői: ``review …``, ``search``, ``export``, ``verify-export``.

Cél:
    Vékony réteg az argumentumok és a szolgáltatások (``review.service``,
    ``review.search``, ``export.service``) között. A review-műveletek a CLI-ből
    ugyanúgy tesztelhetők, mint az M7 IPC-ből (plan.md 15. szakasz).

Kimenet:
    Emberi olvasásra szánt magyar szöveg, vagy ``--json`` esetén pontosan egy
    JSON objektum a stdout-ra. A ``search``, a ``review list`` és a
    ``review history`` a kért chat tartalmat kiírja (ez a parancs célja); a
    többi parancs csak azonosítókat és számokat ír.

Kilépési kódok:
    0 siker; 2 hibás paraméter; 3 érvénytelen bemenet, elavult revízió,
    integritási hiba; 5 részleges export (pl. csak jóváhagyott üzenetek,
    lefedetlen szakasz) – a fájlok elkészültek, de a kimenet nem teljes.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fct_engine.cli.commands import emit_json, resolve_examiner
from fct_engine.cli.exit_codes import ExitCode
from fct_engine.errors import InputError
from fct_engine.export.service import run_export, verify_export
from fct_engine.review import service
from fct_engine.review.search import search_messages
from fct_engine.storage.case import open_case

#: A ``--value-file`` / ``--text-file`` legnagyobb mérete (bájt).
MAX_TEXT_FILE = 1 << 20


def _read_text_file(path: str) -> str:
    """UTF-8 szövegfájl beolvasása (többsoros javításhoz), méretkorláttal.

    Egyetlen záró sortörést levágunk (a szerkesztők automatikusan teszik).
    """
    file = Path(path)
    if not file.is_file():
        raise InputError("value_file_not_found", "A szövegfájl nem található.", {"path": path})
    if file.stat().st_size > MAX_TEXT_FILE:
        raise InputError("value_file_too_large", "A szövegfájl túl nagy.", {"path": path})
    try:
        text = file.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("value_file_encoding", "A szövegfájl nem UTF-8.",
                         {"path": path}) from exc
    if text.endswith("\r\n"):
        return text[:-2]
    return text[:-1] if text.endswith("\n") else text


def _text_arg(value: str | None, file: str | None) -> str | None:
    """Szöveg a kapcsolóból vagy fájlból (legfeljebb az egyik)."""
    if value is not None and file is not None:
        raise InputError("ambiguous_value", "Csak az egyik adható meg: érték vagy fájl.")
    return _read_text_file(file) if file is not None else value


def _bbox(value: str | None) -> tuple[int, int, int, int] | None:
    """``x,y,w,h`` alakú téglalap."""
    if value is None:
        return None
    try:
        x, y, w, h = (int(v) for v in value.split(","))
    except ValueError as exc:
        raise InputError("invalid_bbox", "A téglalap alakja: x,y,szélesség,magasság.",
                         {"bbox": value}) from exc
    return x, y, w, h


def _emit_result(args: argparse.Namespace, result: service.ReviewResult) -> ExitCode:
    """Review-művelet eredményének kiírása."""
    if args.json:
        emit_json(result.to_dict())
    else:
        revs = ", ".join(f"{mid} → rev {rev}" for mid, rev in result.revisions.items())
        print(f"Review ({result.operation}) rögzítve: {revs}")
        if result.created_message_ids:
            print("Új üzenet(ek): " + ", ".join(result.created_message_ids))
    return ExitCode.SUCCESS


def cmd_review(args: argparse.Namespace) -> ExitCode:
    """``review <művelet>``: a kézi javítás műveletei.

    Args:
        args: Feldolgozott argumentumok (a művelet a ``review_command`` mezőben).

    Returns:
        :attr:`ExitCode.SUCCESS`; hibánál ``FctError`` dobódik.
    """
    examiner = resolve_examiner(args.examiner)
    op = args.review_command
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        if op == "list":
            rows = service.list_messages(case, evidence_id=args.evidence_id,
                                         statuses=args.status)
            if args.json:
                emit_json({"schema": "fct.review_list/1", "messages": rows})
            else:
                for r in rows:
                    text = str(r["text"] or "").replace("\n", " ⏎ ")
                    print(f"[{r['segment_index']}:{r['order_index']:03d}] {r['message_id']} "
                          f"rev {r['revision']} <{r['review_status']}> {r['direction']} "
                          f"{','.join(r['flags'])}\n    {text}")  # type: ignore[arg-type]
                print(f"Összesen: {len(rows)} üzenet")
            return ExitCode.SUCCESS
        if op == "history":
            events = service.review_history(case, args.message_id)
            if args.json:
                emit_json({"schema": "fct.review_history/1", "message_id": args.message_id,
                           "events": events})
            else:
                for e in events:
                    print(f"rev {e['revision_before']}→{e['revision_after']} {e['created_utc']} "
                          f"{e['event_type']} {e['field'] or ''} ({e['examiner']}): "
                          f"{e['old_value']} → {e['new_value']} | indok: {e['reason'] or '—'}")
            return ExitCode.SUCCESS
        if op == "update":
            result = service.review_update(
                case, args.message_id, field_name=args.field,
                value=_text_arg(args.value, args.value_file),
                expected_revision=args.expected_revision, reason=args.reason,
                examiner=examiner, unknown=args.unknown,
                source_observation_id=args.source_observation_id)
        elif op == "approve":
            result = service.review_approve(case, args.message_id,
                                            expected_revision=args.expected_revision,
                                            examiner=examiner, reason=args.reason)
        elif op == "exclude":
            result = service.review_exclude(case, args.message_id,
                                            expected_revision=args.expected_revision,
                                            reason=args.reason, examiner=examiner)
        elif op == "revert":
            result = service.review_revert(case, args.message_id,
                                           expected_revision=args.expected_revision,
                                           reason=args.reason, examiner=examiner,
                                           event_id=args.event_id,
                                           to_original=args.to_original)
        elif op == "merge":
            result = service.review_merge(case, args.message_id,
                                          expected_revisions=args.expected_revision,
                                          reason=args.reason, examiner=examiner,
                                          text=_text_arg(args.text, args.text_file))
        elif op == "split":
            sources = ([s.split(",") for s in args.part_sources]
                       if args.part_sources else None)
            result = service.review_split(case, args.message_id, parts=args.part,
                                          expected_revision=args.expected_revision,
                                          reason=args.reason, examiner=examiner,
                                          part_sources=sources)
        elif op == "reorder":
            if (args.after_message_id is None) == (not args.to_start):
                raise InputError("anchor_required",
                                 "Adja meg: --after-message-id vagy --to-start.")
            result = service.review_reorder(case, args.message_id,
                                            expected_revision=args.expected_revision,
                                            after_message_id=args.after_message_id,
                                            reason=args.reason, examiner=examiner)
        else:  # add
            add_text = _text_arg(args.text, args.text_file)
            if add_text is None:
                raise InputError("value_required", "Az üzenet szövege kötelező.")
            result = service.review_add(
                case, args.conversation_id, text=add_text, reason=args.reason, examiner=examiner,
                after_message_id=args.after_message_id, observation_id=args.observation_id,
                frame_id=args.frame_id, bbox=_bbox(args.bbox), direction=args.direction,
                sender_label=args.sender_label, timestamp_raw=args.timestamp_raw)
    return _emit_result(args, result)


def cmd_search(args: argparse.Namespace) -> ExitCode:
    """``search``: teljes szöveges keresés a munkaváltozatban."""
    examiner = resolve_examiner(args.examiner)
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        hits = search_messages(case, args.query, folded=args.folded, prefix=args.prefix,
                               statuses=args.status, include_excluded=args.include_excluded,
                               evidence_id=args.evidence_id, limit=args.limit)
    if args.json:
        emit_json({"schema": "fct.search/1", "query": args.query, "folded": args.folded,
                   "hits": hits})
    else:
        for h in hits:
            text = str(h["text"] or "").replace("\n", " ⏎ ")
            print(f"[{h['segment_index']}:{int(str(h['order_index'])):03d}] {h['message_id']} "
                  f"<{h['review_status']}> ({','.join(h['matched_sources'])})\n"  # type: ignore[arg-type]
                  f"    {text}")
        print(f"Találatok: {len(hits)}")
    return ExitCode.SUCCESS


def cmd_export(args: argparse.Namespace) -> ExitCode:
    """``export``: JSON/CSV/TXT/HTML export manifesttel.

    Returns:
        :attr:`ExitCode.SUCCESS`, illetve részleges exportnál
        :attr:`ExitCode.PARTIAL_RESULT` (5) – a fájlok ilyenkor is elkészültek.
    """
    examiner = resolve_examiner(args.examiner)
    with open_case(Path(args.case_dir), examiner=examiner) as case:
        result = run_export(case, fmt=args.format, examiner=examiner, variant=args.variant,
                            output=Path(args.output) if args.output else None,
                            evidence_ids=args.evidence_id, include_excluded=args.include_excluded,
                            with_history=args.with_history, csv_bom=args.csv_bom)
    if args.json:
        emit_json(result.to_dict())
    else:
        print(f"Export elkészült: {result.export_id}")
        for path in result.files:
            print(f"  {path}")
        print(f"Manifest: {result.manifest_path}\nManifest SHA-256: {result.manifest_sha256}")
        counts = result.counts
        print(f"Üzenetek: {counts['messages_exported']} / {counts['messages_total']} kiadva; "
              f"kihagyva: {counts['omitted'] or 'nincs'}")
        if result.is_partial:
            print("FIGYELEM: RÉSZLEGES EXPORT – " + "; ".join(result.partial_reasons))
    return ExitCode.PARTIAL_RESULT if result.is_partial else ExitCode.SUCCESS


def cmd_verify_export(args: argparse.Namespace) -> ExitCode:
    """``verify-export``: exportfájlok ellenőrzése a manifest alapján."""
    examiner = resolve_examiner(args.examiner)
    manifest = Path(args.manifest)
    if args.case_dir:
        with open_case(Path(args.case_dir), examiner=examiner) as case:
            report = verify_export(manifest, case)
    else:
        report = verify_export(manifest)
    if args.json:
        emit_json(report)
    else:
        for item in report["files"]:  # type: ignore[attr-defined]
            print(f"[{'OK' if item['ok'] else 'HIBA'}] {item['name']}"
                  + (f" ({item['reason']})" if item["reason"] else ""))
        registered = report["registered_match"]
        if registered is not None:
            print("Az ügy exportnaplója szerint a manifest "
                  + ("változatlan." if registered else "NEM egyezik / nincs nyilvántartva."))
        print("Összegzés: " + ("az export ép" if report["ok"] else "INTEGRITÁSI HIBA"))
    return ExitCode.SUCCESS if report["ok"] else ExitCode.INPUT_OR_INTEGRITY_ERROR
