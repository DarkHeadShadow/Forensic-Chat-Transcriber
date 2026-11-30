"""Exportformátumok: JSON, CSV, TXT és statikus HTML (plan.md 8. szakasz).

Cél:
    A formátumfüggetlen pillanatképből (:class:`~fct_engine.export.snapshot.Snapshot`)
    bájtsorozatot állít elő. A fájlba írás, a manifest és a naplózás a
    :mod:`fct_engine.export.service` feladata.

Biztonság:
    - **HTML:** minden adatból származó szöveg ``html.escape``-pel kerül a
      kimenetbe (attribútumban is); külső JS, CSS, betűtípus, CDN nincs; a
      ``Content-Security-Policy`` mindent tilt a beágyazott stíluson és a
      data URI képen (logó) kívül. A forráslinkek csak általunk számolt,
      séma nélküli relatív útvonalak.
    - **CSV:** táblázatkezelőben képletként értelmezhető cella (``=``, ``+``,
      ``-``, ``@``, tabulátor, kocsivissza kezdetű) elé ``'`` kerül (formula
      injection elleni védelem, docs/EXPORT.md). A JSON a nyers értéket adja.
    - Kódolás mindenhol UTF-8; a CSV-hez opcionális BOM (Excel-kompatibilitás).

Jelölés:
    A nem ellenőrzött üzenet sehol nem jelenik meg hitelesítettként: minden
    formátumban szerepel a review-státusz szövegesen; a részleges export
    feltűnő figyelmeztetést kap (HTML/TXT fejléc, JSON mező, manifest).
"""

from __future__ import annotations

import csv
import html
import io
import json
from collections.abc import Callable

from fct_engine import __version__
from fct_engine.export.branding import PALETTE
from fct_engine.export.snapshot import COMPARED_FIELDS, EXPORT_SCHEMA_VERSION, NOTICE, Snapshot

#: A CSV-ben képletként értelmezhető kezdőkarakterek.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

#: Irányok magyarul.
DIRECTION_LABELS = {"incoming": "bejövő", "outgoing": "kimenő", "unknown": "ismeretlen irány"}

#: Státusz-ikonok (a szín mellett szöveg és ikon is jelöl).
STATUS_ICONS = {"verified": "✔", "corrected": "✔", "needs_review": "!", "unreviewed": "?",
                "unreadable": "✖", "excluded": "⊘"}

#: A részlegesség okainak magyar leírása (az ok előtagja szerint).
PARTIAL_LABELS = {
    "no_reconstruction": "a bizonyíték nincs feldolgozva",
    "coverage_gap": "a felvételben lefedetlen szakasz (hiány) van",
    "variant_filter": "csak a jóváhagyott üzenetek szerepelnek",
}


def _header(snapshot: Snapshot, export_id: str, created_utc: str,
            examiner: str) -> dict[str, object]:
    """A JSON export fejrésze."""
    return {
        "export_schema_version": EXPORT_SCHEMA_VERSION, "export_id": export_id,
        "created_utc": created_utc, "created_by": examiner,
        "tool": {"name": "fct_engine", "version": __version__},
        "case_id": snapshot.case_id, "variant": snapshot.variant,
        "is_partial": snapshot.is_partial, "partial_reasons": snapshot.partial_reasons,
        "notice": NOTICE, "filters": snapshot.filters, "counts": snapshot.counts,
        "evidence": snapshot.evidence, "pipeline": snapshot.pipeline, "gaps": snapshot.gaps,
    }


def render_json(snapshot: Snapshot, export_id: str, created_utc: str, examiner: str) -> bytes:
    """Verziózott JSON (contracts/export.schema.json)."""
    document = {**_header(snapshot, export_id, created_utc, examiner),
                "messages": snapshot.messages}
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def render_history_json(snapshot: Snapshot, export_id: str) -> bytes:
    """A review-előzmények külön JSON fájlban."""
    document = {"export_schema_version": EXPORT_SCHEMA_VERSION, "export_id": export_id,
                "kind": "review_history", "events": snapshot.history}
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def csv_safe(value: object) -> str:
    """Cellaérték formula injection elleni védelemmel.

    Args:
        value: A cella értéke.

    Returns:
        Szöveg; ``None`` üres; logikai érték ``1``/``0``; képletként
        értelmezhető kezdés elé ``'`` kerül.
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    text = str(value)
    if text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def _sources_cell(message: dict[str, object]) -> str:
    """A források tömör, gépileg is bontható alakja a CSV-ben."""
    parts = []
    for src in message["sources"]:  # type: ignore[attr-defined]
        bbox = src["bbox"]
        parts.append("|".join(str(x) for x in (
            src["frame_id"], src["pts"] if src["pts"] is not None else "",
            src["video_position_us"] if src["video_position_us"] is not None else "",
            f"{bbox['x']},{bbox['y']},{bbox['width']},{bbox['height']}",
            src["crop_relpath"] or "", src["crop_sha256"] or "", src["role"])))
    return ";".join(parts)


def _write_csv(rows: list[list[object]], bom: bool) -> bytes:
    """CSV bájtok (Excel-kompatibilis sorvég, opcionális BOM)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for row in rows:
        writer.writerow([csv_safe(v) for v in row])
    return ("﻿" if bom else "").encode("utf-8") + buffer.getvalue().encode("utf-8")


#: A CSV oszlopai (az összevető változat további ``raw_*`` oszlopokat kap).
CSV_COLUMNS = ("evidence_id", "segment_index", "order_index", "message_id", "review_status",
               "status_label", "verified", "origin", "direction", "sender_label", "text",
               "text_source", "timestamp_raw", "timestamp_normalized", "timestamp_status",
               "is_partial", "attachment_note", "flags", "revision", "merged_into_message_id",
               "split_from_message_id", "carried_from_message_id")


def render_csv(snapshot: Snapshot, *, bom: bool = False) -> bytes:
    """Üzenetenként egy sor; a források a ``sources`` oszlopban.

    A forrásoszlop formátuma: ``frame_id|pts|video_position_us|x,y,w,h|crop_relpath|
    crop_sha256|role``, több forrás ``;``-vel elválasztva.
    """
    comparison = snapshot.variant == "comparison"
    raw_columns = [f"raw_{name}" for name in [*COMPARED_FIELDS, "order_index"]]
    header: list[object] = [*CSV_COLUMNS, "sources", "evidence_sha256"]
    if comparison:
        header += [*raw_columns, "changed_fields"]
    rows: list[list[object]] = [header]
    for m in snapshot.messages:
        row: list[object] = [
            ";".join(m[c]) if c == "flags" else m[c]  # type: ignore[arg-type]
            for c in CSV_COLUMNS]
        sources = m["sources"]
        evidence_sha = sources[0]["evidence_sha256"] if sources else ""  # type: ignore[index]
        row += [_sources_cell(m), evidence_sha]
        if comparison:
            raw = m["raw"]
            row += [raw.get(name) for name in [*COMPARED_FIELDS, "order_index"]]  # type: ignore[attr-defined]
            row.append(";".join(m["changed_fields"]))  # type: ignore[arg-type]
        rows.append(row)
    return _write_csv(rows, bom)


def render_history_csv(snapshot: Snapshot, *, bom: bool = False) -> bytes:
    """A review-előzmények CSV-ben (az értékek JSON szövegként)."""
    columns = ("review_event_id", "message_id", "event_type", "field", "old_value", "new_value",
               "reason", "examiner", "created_utc", "source_frame_id", "source_observation_id",
               "revision_before", "revision_after")
    rows: list[list[object]] = [list(columns)]
    for event in snapshot.history:
        rows.append([json.dumps(event[c], ensure_ascii=False)
                     if c in ("old_value", "new_value") and event[c] is not None else event[c]
                     for c in columns])
    return _write_csv(rows, bom)


def _position(us: object) -> str:
    """Videópozíció olvasható alakban (óó:pp:mm.mmm)."""
    if us is None:
        return "ismeretlen"
    total = int(str(us)) / 1_000_000
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{int(hours):02d}:{int(minutes):02d}:{seconds:06.3f}"


def _partial_text(snapshot: Snapshot) -> list[str]:
    """A részlegesség okai magyarul."""
    texts = []
    for reason in snapshot.partial_reasons:
        key, _, detail = reason.partition(":")
        label = PARTIAL_LABELS.get(key, key)
        texts.append(f"{label} ({detail})" if detail else label)
    return texts


def render_txt(snapshot: Snapshot, export_id: str, created_utc: str, examiner: str) -> bytes:
    """Ember által olvasható szöveges átirat, forráshivatkozásokkal."""
    out: list[str] = []
    out.append("FCT – Forensic Chat Transcriber – chat-átirat")
    out.append(f"Export: {export_id} · {created_utc} · készítette: {examiner}")
    out.append(f"Változat: {snapshot.variant} · fct_engine {__version__}")
    out.append(NOTICE)
    if snapshot.is_partial:
        out.append("!!! RÉSZLEGES EXPORT: " + "; ".join(_partial_text(snapshot)))
    counts = snapshot.counts
    out.append(f"Üzenetek: {counts['messages_exported']} / {counts['messages_total']} "
               f"(ellenőrzött: {counts['exported_verified']}, nem ellenőrzött: "
               f"{counts['exported_unverified']}; kihagyva: {counts['omitted'] or 'nincs'})")
    for ev in snapshot.evidence:
        out.append(f"Bizonyíték: {ev['original_filename']} · SHA-256 {ev['sha256']} · "
                   f"{ev['integrity_status']}")
    out.append("")
    current: tuple[object, object] | None = None
    for m in snapshot.messages:
        key = (m["evidence_id"], m["segment_index"])
        if key != current:
            current = key
            out.append(f"=== Bizonyíték {m['evidence_id']} · szegmens {m['segment_index']} ===")
        status = str(m["review_status"])
        meta = [f"[{int(str(m['order_index'])):03d}]",
                f"<{STATUS_ICONS.get(status, '?')} {m['status_label']}>",
                DIRECTION_LABELS.get(str(m["direction"]), str(m["direction"]))]
        if m["sender_label"]:
            meta.append(f"feladó: {m['sender_label']}")
        meta.append(f"idő: {m['timestamp_raw'] or 'ismeretlen'}")
        if m["is_partial"]:
            meta.append("részleges")
        out.append(" · ".join(meta))
        for line in str(m["text"] or "(nincs felismert szöveg)").splitlines():
            out.append(f"    {line}")
        if snapshot.variant == "comparison" and m.get("changed_fields"):
            raw = m["raw"]
            out.append(f"    nyers OCR: {raw['text'] or '(nincs)'}")  # type: ignore[index]
            out.append(f"    változott: {', '.join(m['changed_fields'])}")  # type: ignore[arg-type]
        for src in m["sources"]:  # type: ignore[attr-defined]
            bbox = src["bbox"]
            out.append(f"    forrás: képkocka #{src['decode_index']} · PTS {src['pts']} · "
                       f"{_position(src['video_position_us'])} · bbox {bbox['x']},{bbox['y']},"
                       f"{bbox['width']},{bbox['height']} · kivágás {src['crop_relpath']} "
                       f"(SHA-256 {src['crop_sha256']})")
    out.append("")
    return "\r\n".join(out).encode("utf-8")


def _e(value: object) -> str:
    """HTML-escape (attribútumban is biztonságos)."""
    return html.escape("" if value is None else str(value), quote=True)


def _safe_link(link: object) -> str | None:
    """Csak séma nélküli relatív link adható ki (``javascript:`` stb. kizárva)."""
    if not isinstance(link, str) or not link or ":" in link or link.startswith(("/", "\\")):
        return None
    return link


_CSS = """
:root {{ --bg: {background}; --panel: {panel}; --accent: {accent}; --hl: {highlight};
  --sec: {secondary}; --text: {text}; --ok: {verified}; --warn: {needs_review};
  --err: {error}; }}
body {{ margin: 0; font-family: "Segoe UI", Arial, sans-serif; background: #F7FAFD;
  color: var(--bg); }}
header {{ background: var(--bg); color: var(--text); padding: 16px 24px; display: flex;
  align-items: center; gap: 24px; }}
header .logo {{ background: var(--text); border-radius: 8px; padding: 8px 12px; }}
header .logo img {{ height: 56px; width: auto; display: block; }}
header h1 {{ font-size: 20px; margin: 0; }}
header p {{ margin: 4px 0 0; color: var(--sec); font-size: 13px; }}
main {{ padding: 16px 24px; max-width: 1100px; }}
.notice {{ border-left: 4px solid var(--accent); background: #E8F3FC; padding: 8px 12px; }}
.partial {{ border: 2px solid var(--err); background: #FDECEC; color: #7F1D1D;
  padding: 10px 12px; font-weight: 600; margin: 12px 0; }}
table.meta {{ border-collapse: collapse; margin: 12px 0; font-size: 13px; }}
table.meta td, table.meta th {{ border: 1px solid #C9D6E3; padding: 4px 8px; text-align: left; }}
h2 {{ color: var(--panel); border-bottom: 2px solid var(--hl); padding-bottom: 4px; }}
.msg {{ border: 1px solid #C9D6E3; border-radius: 10px; padding: 8px 12px; margin: 10px 0;
  background: #FFFFFF; max-width: 80%; }}
.msg.outgoing {{ margin-left: auto; background: #EAF4FD; }}
.msg .meta {{ font-size: 12px; color: #3B4A5A; display: flex; gap: 10px; flex-wrap: wrap; }}
.badge {{ font-weight: 700; padding: 0 6px; border-radius: 4px; color: #FFFFFF; }}
.badge.ok {{ background: #15803D; }} .badge.warn {{ background: #B45309; }}
.badge.err {{ background: #B91C1C; }}
.status-ok {{ border-left: 6px solid var(--ok); }}
.status-warn {{ border-left: 6px solid var(--warn); }}
.status-err {{ border-left: 6px solid var(--err); }}
.text {{ white-space: pre-wrap; margin: 6px 0; font-size: 15px; }}
.raw {{ white-space: pre-wrap; color: #5B6B7B; font-size: 13px; border-top: 1px dashed #C9D6E3;
  padding-top: 4px; }}
details {{ font-size: 12px; }}
details table {{ border-collapse: collapse; }}
details td, details th {{ border: 1px solid #DDE6EF; padding: 2px 6px; }}
footer {{ padding: 12px 24px; font-size: 12px; color: #3B4A5A; }}
"""


def _status_class(status: str) -> tuple[str, str]:
    """(szegély-osztály, jelvény-osztály) a státuszhoz."""
    if status in ("verified", "corrected"):
        return "status-ok", "ok"
    if status in ("unreadable", "excluded"):
        return "status-err", "err"
    return "status-warn", "warn"


def render_html(snapshot: Snapshot, export_id: str, created_utc: str, examiner: str,
                logo_uri: str) -> bytes:
    """Statikus, önálló HTML riport (külső erőforrás nélkül, beágyazott logóval)."""
    parts: list[str] = []
    add: Callable[[str], None] = parts.append
    add("<!DOCTYPE html>\n<html lang=\"hu\">\n<head>\n<meta charset=\"utf-8\">\n")
    add("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; "
        "img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'\">\n")
    add("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n")
    add(f"<title>FCT chat-átirat – {_e(export_id)}</title>\n")
    add(f"<style>{_CSS.format(**PALETTE)}</style>\n</head>\n<body>\n")
    add(f"<header><div class=\"logo\"><img src=\"{_e(logo_uri)}\" alt=\"FCT – Forensic Chat "
        "Transcriber\"></div><div><h1>Chat-átirat (FCT export)</h1>")
    add(f"<p>Export: {_e(export_id)} · {_e(created_utc)} · készítette: {_e(examiner)} · "
        f"változat: {_e(snapshot.variant)} · fct_engine {_e(__version__)}</p></div></header>\n")
    add("<main>\n")
    add(f"<p class=\"notice\">{_e(NOTICE)}</p>\n")
    if snapshot.is_partial:
        add("<div class=\"partial\" role=\"alert\">⚠ RÉSZLEGES EXPORT: "
            f"{_e('; '.join(_partial_text(snapshot)))}</div>\n")
    counts = snapshot.counts
    add("<table class=\"meta\"><tr><th>Üzenetek (kiadva / összes)</th>"
        f"<td>{_e(counts['messages_exported'])} / {_e(counts['messages_total'])}</td></tr>"
        f"<tr><th>Ellenőrzött / nem ellenőrzött</th><td>{_e(counts['exported_verified'])} / "
        f"{_e(counts['exported_unverified'])}</td></tr>"
        f"<tr><th>Kihagyva (státusz szerint)</th><td>{_e(counts['omitted'] or 'nincs')}</td>"
        "</tr></table>\n")
    add("<table class=\"meta\"><tr><th>Bizonyíték</th><th>SHA-256</th><th>Integritás</th></tr>")
    for ev in snapshot.evidence:
        add(f"<tr><td>{_e(ev['original_filename'])}</td><td><code>{_e(ev['sha256'])}</code></td>"
            f"<td>{_e(ev['integrity_status'])}</td></tr>")
    add("</table>\n")
    current: tuple[object, object] | None = None
    for m in snapshot.messages:
        key = (m["evidence_id"], m["segment_index"])
        if key != current:
            current = key
            add(f"<h2>Szegmens {_e(m['segment_index'])} <small>(bizonyíték "
                f"{_e(m['evidence_id'])})</small></h2>\n")
        status = str(m["review_status"])
        border, badge = _status_class(status)
        direction = str(m["direction"])
        add(f"<article class=\"msg {_e(direction)} {border}\" id=\"m-{_e(m['message_id'])}\">")
        add("<div class=\"meta\">"
            f"<span class=\"badge {badge}\">{_e(STATUS_ICONS.get(status, '?'))} "
            f"{_e(m['status_label'])}</span>"
            f"<span>#{_e(m['order_index'])}</span>"
            f"<span>{_e(DIRECTION_LABELS.get(direction, direction))}</span>"
            f"<span>feladó: {_e(m['sender_label'] or 'ismeretlen')}</span>"
            f"<span>idő: {_e(m['timestamp_raw'] or 'ismeretlen')}</span>")
        if m["is_partial"]:
            add("<span>részleges</span>")
        if m["text_source"] == "review":
            add("<span>kézzel javított szöveg</span>")
        add("</div>")
        add(f"<div class=\"text\">{_e(m['text'] or '(nincs felismert szöveg)')}</div>")
        if snapshot.variant == "comparison" and m.get("changed_fields"):
            raw = m["raw"]
            add(f"<div class=\"raw\">Nyers OCR: {_e(raw['text'] or '(nincs)')}<br>"  # type: ignore[index]
                f"Változott mezők: {_e(', '.join(m['changed_fields']))}</div>")  # type: ignore[arg-type]
        add("<details><summary>Források</summary><table><tr><th>Képkocka</th><th>PTS</th>"
            "<th>Pozíció</th><th>bbox</th><th>Kivágás (SHA-256)</th><th>OCR</th></tr>")
        for src in m["sources"]:  # type: ignore[attr-defined]
            bbox = src["bbox"]
            crop_link = _safe_link(src["crop_link"])
            crop_name = _e(src["crop_relpath"] or "—")
            crop = (f"<a href=\"{_e(crop_link)}\">{crop_name}</a>" if crop_link else crop_name)
            ocr = src["ocr"]
            ocr_text = (f"{ocr['engine']} {ocr['engine_version']}" if ocr else "—")
            add(f"<tr><td>#{_e(src['decode_index'])}</td><td>{_e(src['pts'])}</td>"
                f"<td>{_e(_position(src['video_position_us']))}</td>"
                f"<td>{_e(bbox['x'])},{_e(bbox['y'])},{_e(bbox['width'])},{_e(bbox['height'])}"
                f"</td><td>{crop}<br><code>{_e(src['crop_sha256'])}</code></td>"
                f"<td>{_e(ocr_text)}</td></tr>")
        add("</table></details></article>\n")
    add("</main>\n<footer>Készült az FCT – Forensic Chat Transcriber offline feldolgozómotorral. "
        "Az exportfájlok SHA-256 lenyomata a mellékelt manifestben található.</footer>\n")
    add("</body>\n</html>\n")
    return "".join(parts).encode("utf-8")
