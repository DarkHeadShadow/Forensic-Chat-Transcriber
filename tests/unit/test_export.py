"""Az export egységtesztjei (plan.md 8. és 15. szakasz, M6).

Ellenőrzött követelmények:
    - JSON: a verziózott séma (contracts/export.schema.json) szerinti szerkezet,
      minden üzenetnél review-státusz és forráshivatkozás (evidence SHA-256,
      frame ID, PTS, bbox, relatív kivágás-link);
    - HTML: escape-elt, külső JS/CSS/font/CDN nélkül, CSP-vel, a jóváhagyott
      logó beágyazva (B7); a státusz szövegesen is jelölt;
    - CSV: formula injection elleni védelem, opcionális BOM;
    - változatok: munkaváltozat, nyers OCR, csak jóváhagyott (részleges
      jelöléssel), összehasonlító; a kizártak darabszáma a manifestben;
    - a nem ellenőrzött üzenet nem jelenik meg hitelesítettként;
    - manifest: SHA-256 a fájlokról, ellenőrzés (ép / módosult fájl /
      módosult manifest); export napló és audit esemény;
    - felülírás tilos; INVALID bizonyíték és módosult kivágás → export tiltva;
    - a review-előzmények külön exportálhatók.

Előfeltételek:
    Videó nélküli, kész munkaváltozatú ügy (``review_seed``).
"""

from __future__ import annotations

import base64
import csv
import io
import json
import stat
from pathlib import Path

import pytest

from fct_engine.errors import InputError, IntegrityError
from fct_engine.export.branding import REPORT_LOGO, default_assets_dir
from fct_engine.export.service import run_export, verify_export
from fct_engine.export.writers import csv_safe
from fct_engine.review import service
from fct_engine.storage.case import CaseHandle
from review_seed import Seeded, SeedMessage, check_schema, seed_case
from tests_support import EXAMINER

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
HOSTILE = "<script>alert('x')</script> & \"idéző\""
FORMULA = "=HYPERLINK(\"http://x\",\"kattints\")"


@pytest.fixture
def seeded(case: CaseHandle) -> Seeded:
    """Munkaváltozat review-döntésekkel: javított+jóváhagyott, jóváhagyott, kizárt, nyers."""
    seeded = seed_case(case, [SeedMessage("Szia, holnap talalkozunk?"),
                              SeedMessage(HOSTILE, "outgoing"),
                              SeedMessage(FORMULA),
                              SeedMessage("Reklám", flags=["low_confidence"]),
                              SeedMessage("Utolsó üzenet", "outgoing")])
    m = seeded.message_ids
    service.review_update(case, m[0], field_name="text", value="Szia, holnap találkozunk?",
                          expected_revision=1, reason="ékezet", examiner=EXAMINER)
    service.review_approve(case, m[0], expected_revision=2, examiner=EXAMINER)
    service.review_approve(case, m[1], expected_revision=1, examiner=EXAMINER)
    service.review_exclude(case, m[3], expected_revision=1, reason="nem chatüzenet",
                           examiner=EXAMINER)
    service.review_reorder(case, m[4], expected_revision=1, after_message_id=m[0],
                           reason="sorrend", examiner=EXAMINER)
    return seeded


def export(case: CaseHandle, fmt: str, name: str, **kwargs: object) -> tuple[Path, dict]:  # type: ignore[type-arg]
    """Export az ügy exports mappájába; (fájl, manifest) pár."""
    out = case.root / "exports" / name
    result = run_export(case, fmt=fmt, examiner=EXAMINER, output=out, **kwargs)  # type: ignore[arg-type]
    manifest = json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))
    return out, manifest


def test_json_matches_schema_with_sources(case: CaseHandle, seeded: Seeded) -> None:
    """JSON: séma szerinti, státusz és teljes forráshivatkozás minden üzenetnél."""
    out, manifest = export(case, "json", "e.json")
    data = json.loads(out.read_text(encoding="utf-8"))
    schema = json.loads((CONTRACTS / "export.schema.json").read_text(encoding="utf-8"))
    assert check_schema(data, schema) == []
    manifest_schema = json.loads((CONTRACTS / "export-manifest.schema.json")
                                 .read_text(encoding="utf-8"))
    assert check_schema(manifest, manifest_schema) == []
    messages = data["messages"]
    # A kizárt üzenet alapértelmezésben kimarad, de meg van számolva.
    assert len(messages) == 4 and data["counts"]["omitted"] == {"excluded": 1}
    assert [m["order_index"] for m in messages] == [0, 1, 2, 3]
    first = messages[0]
    assert first["text"] == "Szia, holnap találkozunk?" and first["text_source"] == "review"
    assert first["review_status"] == "corrected" and first["verified"] is True
    unverified = [m for m in messages if not m["verified"]]
    assert {m["review_status"] for m in unverified} == {"unreviewed"}
    src = first["sources"][0]
    evidence_sha = case.conn.execute("SELECT sha256 FROM evidence").fetchone()[0]
    assert src["evidence_sha256"] == evidence_sha and src["frame_id"] == seeded.frame_ids[0]
    assert src["pts"] == 0 and src["time_base"] == [1, 1000]
    assert src["bbox"] == {"x": 10, "y": 10, "width": 200, "height": 80}
    # A relatív link az exportfájl mappájából a kivágásra mutat.
    assert (out.parent / src["crop_link"]).resolve() == (case.root / src["crop_relpath"]).resolve()
    assert src["ocr"]["engine"] == "tesseract"
    kinds = {j["kind"] for j in data["pipeline"]}
    assert kinds == {"frames", "layout", "ocr", "reconstruct"}
    assert data["is_partial"] is False and "nem automatikusan hiteles" in data["notice"]


def test_html_is_escaped_self_contained_and_branded(case: CaseHandle, seeded: Seeded) -> None:
    """HTML: escape, CSP, nincs külső erőforrás, a jóváhagyott logó beágyazva."""
    out, _ = export(case, "html", "r.html")
    page = out.read_text(encoding="utf-8")
    assert "<script" not in page
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in page
    assert "Content-Security-Policy" in page and "default-src 'none'" in page
    for forbidden in ("<link", "src=\"http", "src='http", "@import", "url(http"):
        assert forbidden not in page
    logo = (default_assets_dir() / REPORT_LOGO).read_bytes()
    assert "data:image/png;base64," + base64.b64encode(logo).decode("ascii") in page
    # A státusz szövegesen is szerepel (nem csak színnel).
    assert "ellenőrzött, javított" in page and "nem ellenőrzött" in page


def test_html_refuses_modified_logo(case: CaseHandle, seeded: Seeded, tmp_path: Path,
                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Módosított logó nem kerülhet a riportba (az eredeti arculati fájl védett)."""
    fake = tmp_path / "assets"
    (fake / "logos").mkdir(parents=True)
    source = default_assets_dir()
    (fake / "SHA256SUMS").write_bytes((source / "SHA256SUMS").read_bytes())
    (fake / REPORT_LOGO).write_bytes((source / REPORT_LOGO).read_bytes() + b"x")
    monkeypatch.setenv("FCT_ASSETS_DIR", str(fake))
    with pytest.raises(Exception) as info:  # noqa: PT011 - a kód a lényeg
        export(case, "html", "x.html")
    assert getattr(info.value, "code", None) == "branding_asset_modified"


def test_csv_formula_injection_and_bom(case: CaseHandle, seeded: Seeded) -> None:
    """CSV: képletként értelmezhető cella védve; BOM kérésre."""
    assert csv_safe("=1+1") == "'=1+1" and csv_safe("-5") == "'-5" and csv_safe("@x") == "'@x"
    assert csv_safe("Szia") == "Szia" and csv_safe(None) == "" and csv_safe(True) == "1"
    out, _ = export(case, "csv", "t.csv", csv_bom=True)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    texts = [r["text"] for r in rows]
    assert "'" + FORMULA in texts and FORMULA not in texts
    assert all(r["sources"] for r in rows)


def test_variants_raw_approved_comparison(case: CaseHandle, seeded: Seeded) -> None:
    """Nyers OCR, csak jóváhagyott (részleges), összehasonlító változat."""
    m = seeded.message_ids
    raw_out, _ = export(case, "json", "raw.json", variant="raw")
    raw = json.loads(raw_out.read_text(encoding="utf-8"))["messages"]
    # A nyers változat: OCR-szöveg, eredeti sorrend, a kizárt is benne van.
    assert [r["message_id"] for r in raw] == m
    assert raw[0]["text"] == "Szia, holnap talalkozunk?" and raw[0]["text_source"] == "ocr"

    approved_out, manifest = export(case, "json", "ok.json", variant="approved")
    approved = json.loads(approved_out.read_text(encoding="utf-8"))
    assert [x["message_id"] for x in approved["messages"]] == [m[0], m[1]]
    assert approved["is_partial"] and manifest["is_partial"]
    assert manifest["counts"]["omitted"] == {"excluded": 1, "unreviewed": 2}

    cmp_out, _ = export(case, "json", "cmp.json", variant="comparison")
    cmp_messages = {x["message_id"]: x for x in
                    json.loads(cmp_out.read_text(encoding="utf-8"))["messages"]}
    assert cmp_messages[m[0]]["changed_fields"] == ["text"]
    assert cmp_messages[m[0]]["raw"]["text"] == "Szia, holnap talalkozunk?"
    assert "order_index" in cmp_messages[m[4]]["changed_fields"]
    assert cmp_messages[m[1]]["changed_fields"] == []


def test_txt_marks_partial_and_status(case: CaseHandle, seeded: Seeded) -> None:
    """TXT: részleges export feltűnő jelölése; státusz minden üzenetnél."""
    out, _ = export(case, "txt", "a.txt", variant="approved")
    text = out.read_text(encoding="utf-8")
    assert "!!! RÉSZLEGES EXPORT" in text and "csak a jóváhagyott" in text
    assert text.count("ellenőrzött") >= 2 and "forrás: képkocka #0" in text


def test_manifest_verification_and_registration(case: CaseHandle, seeded: Seeded) -> None:
    """Manifest: ép export; módosult fájl; módosult manifest; napló és audit."""
    out, manifest = export(case, "json", "v.json", with_history=True)
    manifest_path = out.with_name("v.json.manifest.json")
    report = verify_export(manifest_path, case)
    assert report["ok"] and report["registered_match"] is True
    assert {f["name"] for f in manifest["files"]} == {"v.json", "v.history.json"}
    history = json.loads(out.with_name("v.history.json").read_text(encoding="utf-8"))
    assert {e["event_type"] for e in history["events"]} >= {"update", "approve", "reorder"}
    row = case.conn.execute("SELECT * FROM exports").fetchone()
    assert row["output_relpath"] == "exports/v.json" and row["format"] == "json"
    assert case.conn.execute("SELECT COUNT(*) FROM audit_events WHERE action = 'export'"
                             ).fetchone()[0] == 1
    # Módosult exportfájl.
    out.write_bytes(out.read_bytes().replace(b"Szia", b"Szio"))
    report = verify_export(manifest_path)
    assert not report["ok"]
    assert [f["reason"] for f in report["files"]] == ["hash_mismatch", None]
    # Módosult manifest (pl. a hash-t „javították”): az ügy naplója leleplezi.
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    import hashlib

    data["files"][0]["sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(data), encoding="utf-8")
    assert verify_export(manifest_path)["ok"]  # ügy nélkül nem látszik…
    assert not verify_export(manifest_path, case)["ok"]  # …az ügy naplójával igen


def test_overwrite_refused(case: CaseHandle, seeded: Seeded) -> None:
    """Létező kimenet: az export megtagadva, a meglévő fájl érintetlen."""
    out, _ = export(case, "json", "same.json")
    before = out.read_bytes()
    with pytest.raises(InputError) as info:
        export(case, "csv", "same.json")
    assert info.value.code == "export_exists"
    assert out.read_bytes() == before
    with pytest.raises(InputError) as info:
        run_export(case, fmt="json", examiner=EXAMINER,
                   output=case.root / "nincs ilyen mappa" / "x.json")
    assert info.value.code == "export_dir_missing"


def test_invalid_evidence_and_tampered_crop_block_export(case: CaseHandle,
                                                         seeded: Seeded) -> None:
    """INVALID bizonyíték, illetve módosult kivágás: nincs export, nem marad fájl."""
    crop = case.conn.execute("SELECT crop_relpath FROM observations WHERE observation_id = ?",
                             (seeded.observation_ids[0],)).fetchone()[0]
    path = case.root / crop
    path.chmod(stat.S_IWRITE | stat.S_IREAD)
    path.write_bytes(path.read_bytes() + b"\x00")
    with pytest.raises(IntegrityError) as info:
        export(case, "json", "bad.json")
    assert info.value.code == "crop_tampered"
    assert not (case.root / "exports" / "bad.json").exists()
    case.conn.execute("UPDATE evidence SET integrity_status = 'INVALID'")
    with pytest.raises(IntegrityError) as info:
        export(case, "json", "bad2.json")
    assert info.value.code == "evidence_invalid"


def test_include_excluded_marks_them(case: CaseHandle, seeded: Seeded) -> None:
    """Kérésre a kizárt üzenet is megjelenik, kizártként jelölve."""
    out, manifest = export(case, "json", "all.json", include_excluded=True)
    messages = json.loads(out.read_text(encoding="utf-8"))["messages"]
    excluded = [x for x in messages if x["review_status"] == "excluded"]
    assert len(excluded) == 1 and excluded[0]["verified"] is False
    assert manifest["counts"]["omitted"] == {}
