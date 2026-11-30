"""Exportfeladat: pillanatkép → fájlok → SHA-256 manifest → napló (plan.md 8. szakasz).

Cél:
    Egy ügy (vagy kijelölt bizonyítékai) munkaváltozatának kiadása JSON, CSV,
    TXT vagy HTML formátumban, választható változattal (lásd
    :mod:`fct_engine.export.snapshot`), opcionálisan a review-előzményekkel.

Folyamat:
    1. Célútvonalak ellenőrzése: a célmappa létezik, nem link/junction; egyik
       kimeneti fájl sem létezik (**felülírás tilos**).
    2. Pillanatkép egy olvasási tranzakcióban (integritás-ellenőrzéssel).
    3. Fájlok írása kizárólagos létrehozással (``xb``), fsync-kel; a manifest
       készül utoljára – manifest nélküli fájl befejezetlen exportot jelez.
    4. ``exports`` rekord és audit esemény egy tranzakcióban (a manifest
       lenyomatával). Hiba esetén a már kiírt fájlok törlődnek.

Manifest (``<kimenet>.manifest.json``):
    Az exportfájlok neve (a manifesthez relatívan), SHA-256 lenyomata és
    mérete; az export azonosítója, ideje, készítője, beállításai, változata,
    darabszámai, kihagyásai és a részlegesség okai; a bizonyítékok lenyomatai
    és a feldolgozási feladatok. A manifest saját lenyomata az ügy
    adatbázisába és az audit naplóba kerül.

Korlátozások:
    Az export nem automatikusan hiteles jegyzőkönyv (a fájlok fejlécében és a
    manifestben is szerepel). Chat tartalom nem kerül az audit naplóba.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from fct_engine import __version__
from fct_engine.errors import InputError
from fct_engine.export.branding import logo_data_uri
from fct_engine.export.snapshot import EXPORT_SCHEMA_VERSION, NOTICE, build_snapshot
from fct_engine.export.writers import (
    render_csv,
    render_history_csv,
    render_history_json,
    render_html,
    render_json,
    render_txt,
)
from fct_engine.storage import audit, db
from fct_engine.storage.case import CaseHandle
from fct_engine.timestamps import utc_now_iso

#: Támogatott formátumok és kiterjesztéseik.
FORMATS = {"json": ".json", "csv": ".csv", "txt": ".txt", "html": ".html"}

#: A manifest formátumazonosítója.
MANIFEST_SCHEMA = "fct.export_manifest/1"


@dataclass(frozen=True)
class ExportResult:
    """Egy elkészült export összesítése."""

    export_id: str
    files: list[str]
    manifest_path: str
    manifest_sha256: str
    is_partial: bool
    partial_reasons: list[str]
    counts: dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható alak."""
        return {"schema": "fct.export_result/1", "export_id": self.export_id,
                "files": self.files, "manifest_path": self.manifest_path,
                "manifest_sha256": self.manifest_sha256, "is_partial": self.is_partial,
                "partial_reasons": self.partial_reasons, "counts": self.counts}


def _is_link(path: Path) -> bool:
    """Szimbolikus link vagy (Windows) junction."""
    return path.is_symlink() or path.is_junction()


def _targets(output: Path, fmt: str, with_history: bool) -> tuple[Path, Path | None, Path]:
    """A kimeneti fájlok útvonalai (export, előzmény, manifest)."""
    history = None
    if with_history:
        ext = ".csv" if fmt == "csv" else ".json"
        history = output.with_name(f"{output.stem}.history{ext}")
    manifest = output.with_name(f"{output.name}.manifest.json")
    return output, history, manifest


def _check_targets(paths: list[Path]) -> None:
    """Célmappa és felülírás-védelem.

    Raises:
        InputError: Nem létező / linkelt célmappa, vagy már létező kimeneti fájl.
    """
    parent = paths[0].parent
    if not parent.is_dir():
        raise InputError("export_dir_missing", "A célmappa nem létezik.", {"dir": str(parent)})
    current = parent
    while True:
        if _is_link(current):
            raise InputError("export_dir_is_link",
                             "A célmappa (vagy egy szülője) link vagy junction; nem követjük.",
                             {"dir": str(current)})
        if current.parent == current:
            break
        current = current.parent
    existing = [str(p) for p in paths if p.exists() or _is_link(p)]
    if existing:
        raise InputError("export_exists",
                         "A kimeneti fájl már létezik; az export nem ír felül fájlt.",
                         {"paths": existing})


def _write_exclusive(path: Path, data: bytes) -> None:
    """Kizárólagos létrehozás (létező fájlt soha nem ír felül), fsync-kel."""
    with path.open("xb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def _relpath_in_case(case: CaseHandle, path: Path) -> str:
    """Az ügymappán belüli útvonal relatívan, különben abszolút."""
    try:
        return path.relative_to(case.root).as_posix()
    except ValueError:
        return str(path)


def run_export(case: CaseHandle, *, fmt: str, examiner: str, variant: str = "current",
               output: Path | None = None, evidence_ids: list[str] | None = None,
               include_excluded: bool = False, with_history: bool = False,
               csv_bom: bool = False) -> ExportResult:
    """Export készítése.

    Args:
        case: A megnyitott ügy.
        fmt: ``json``, ``csv``, ``txt`` vagy ``html``.
        examiner: Vizsgálóazonosító.
        variant: ``current`` (alapértelmezés), ``raw``, ``approved``, ``comparison``.
        output: A kimeneti fájl; hiányában ``<ügy>/exports/<idő>_<változat>.<kit>``.
        evidence_ids: Csak ezek a bizonyítékok.
        include_excluded: A kizárt üzenetek is (jelölve).
        with_history: A review-előzmények külön fájlban.
        csv_bom: UTF-8 BOM a CSV elején (Excel).

    Returns:
        Az export összesítése.

    Raises:
        InputError: Ismeretlen formátum/változat, létező cél, rossz célmappa.
        IntegrityError: INVALID bizonyíték, módosult forrásfájl.
        ProcessingError: A jóváhagyott logó hiányzik vagy módosult (HTML).
    """
    if fmt not in FORMATS:
        raise InputError("invalid_format", "Ismeretlen exportformátum.",
                         {"format": fmt, "allowed": sorted(FORMATS)})
    export_id = str(uuid.uuid4())
    created = utc_now_iso()
    if output is None:
        stamp = created.replace(":", "").replace("-", "").split(".")[0]
        output = case.root / "exports" / f"{stamp}_{variant}{FORMATS[fmt]}"
    output = Path(os.path.abspath(output))
    main, history_path, manifest_path = _targets(output, fmt, with_history)
    all_paths = [p for p in (main, history_path, manifest_path) if p is not None]
    _check_targets(all_paths)
    logo = logo_data_uri() if fmt == "html" else ""
    snapshot = build_snapshot(case, variant=variant, output_dir=main.parent,
                              evidence_ids=evidence_ids, include_excluded=include_excluded,
                              with_history=with_history)
    if fmt == "json":
        body = render_json(snapshot, export_id, created, examiner)
    elif fmt == "csv":
        body = render_csv(snapshot, bom=csv_bom)
    elif fmt == "txt":
        body = render_txt(snapshot, export_id, created, examiner)
    else:
        body = render_html(snapshot, export_id, created, examiner, logo)
    outputs: list[tuple[Path, bytes, str]] = [(main, body, "export")]
    if history_path is not None:
        data = (render_history_csv(snapshot, bom=csv_bom) if fmt == "csv"
                else render_history_json(snapshot, export_id))
        outputs.append((history_path, data, "review_history"))
    settings = {**snapshot.filters, "format": fmt, "csv_bom": csv_bom}
    manifest = {
        "schema": MANIFEST_SCHEMA, "export_schema_version": EXPORT_SCHEMA_VERSION,
        "export_id": export_id, "created_utc": created, "created_by": examiner,
        "tool": {"name": "fct_engine", "version": __version__}, "case_id": case.case_id,
        "format": fmt, "variant": variant, "settings": settings,
        "is_partial": snapshot.is_partial, "partial_reasons": snapshot.partial_reasons,
        "counts": snapshot.counts, "notice": NOTICE,
        "evidence": [{"evidence_id": e["evidence_id"], "sha256": e["sha256"],
                      "sha512": e["sha512"], "integrity_status": e["integrity_status"]}
                     for e in snapshot.evidence],
        "pipeline": snapshot.pipeline,
        "files": [{"name": path.name, "role": role, "size_bytes": len(data),
                   "sha256": hashlib.sha256(data).hexdigest()} for path, data, role in outputs],
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
    written: list[Path] = []
    try:
        for path, data, _ in [*outputs, (manifest_path, manifest_bytes, "manifest")]:
            _write_exclusive(path, data)
            written.append(path)
        with db.transaction(case.conn):
            case.conn.execute(
                "INSERT INTO exports (export_id, case_id, format, variant, output_relpath, "
                "manifest_sha256, settings_json, is_partial, created_utc, created_by) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (export_id, case.case_id, fmt, variant, _relpath_in_case(case, main),
                 manifest_sha, audit.canonical_json(settings), int(snapshot.is_partial),
                 created, examiner))
            audit.append_event(
                case.conn, actor=examiner, action="export", object_id=export_id,
                details={"format": fmt, "variant": variant, "manifest_sha256": manifest_sha,
                         "files": manifest["files"], "is_partial": snapshot.is_partial,
                         "partial_reasons": snapshot.partial_reasons,
                         "counts": snapshot.counts, "settings": settings})
    except BaseException:
        # Félbemaradt export: a kiírt fájlokat eltávolítjuk (csak a sajátjainkat).
        for path in written:
            path.unlink(missing_ok=True)
        raise
    return ExportResult(export_id, [str(p) for p, _, _ in outputs], str(manifest_path),
                        manifest_sha, snapshot.is_partial, snapshot.partial_reasons,
                        snapshot.counts)


def verify_export(manifest_path: Path, case: CaseHandle | None = None) -> dict[str, object]:
    """Egy export ellenőrzése a manifest alapján (az ügy nélkül is használható).

    Args:
        manifest_path: A ``.manifest.json`` fájl.
        case: Ha megadott, a manifest lenyomatát az ügy ``exports`` naplójával is
            összeveti (a manifest maga sem módosulhatott).

    Returns:
        Jelentés: ``ok``, fájlonkénti eredmény, a manifest lenyomata és – ügy
        megadásakor – a nyilvántartott lenyomattal való egyezés.

    Raises:
        InputError: Hiányzó, olvashatatlan vagy ismeretlen formátumú manifest.
    """
    if not manifest_path.is_file():
        raise InputError("manifest_not_found", "A manifest nem található.",
                         {"path": str(manifest_path)})
    raw = manifest_path.read_bytes()
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputError("manifest_invalid", "A manifest nem érvényes JSON.",
                         {"error": str(exc)}) from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA:
        raise InputError("manifest_invalid", "Ismeretlen manifestformátum.",
                         {"schema": manifest.get("schema") if isinstance(manifest, dict)
                          else None})
    results = []
    for entry in manifest.get("files", []):
        name = str(entry.get("name", ""))
        # Csak a manifest melletti, egyszerű fájlnév fogadható el (útvonal-bejárás ellen).
        if not name or Path(name).name != name:
            results.append({"name": name, "ok": False, "reason": "invalid_name"})
            continue
        path = manifest_path.parent / name
        if not path.is_file():
            results.append({"name": name, "ok": False, "reason": "missing"})
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        ok = digest == entry.get("sha256")
        results.append({"name": name, "ok": ok, "reason": None if ok else "hash_mismatch"})
    manifest_sha = hashlib.sha256(raw).hexdigest()
    registered: bool | None = None
    if case is not None:
        row = case.conn.execute("SELECT manifest_sha256 FROM exports WHERE export_id = ?",
                                (manifest.get("export_id"),)).fetchone()
        registered = row is not None and row[0] == manifest_sha
    ok = bool(results) and all(r["ok"] for r in results) and registered is not False
    return {"schema": "fct.export_verify/1", "ok": ok, "export_id": manifest.get("export_id"),
            "manifest_sha256": manifest_sha, "registered_match": registered, "files": results}
