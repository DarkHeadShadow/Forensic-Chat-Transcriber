"""Alpha release gate (M8, plan.md 10. szakasz).

Cél:
    „Kötelező alpha gate: minden kritikus integritás, provenance, offline,
    XSS/CSV és ismétlődő üzenet teszt sikeres; egyéb célok elmaradását
    dokumentáld és korlátozd a támogatott profilt.”

Működés:
    1. A kritikus tesztcsoportok futtatása (pytest, a desktop tesztfuttató a
       UI Automation smoke teszttel együtt). Egyetlen hiba vagy kihagyás is
       bukást jelent – kihagyás csak a kifejezett, indokolt engedélylista
       (ALLOWED_SKIPS) szerint fogadható el, és a jelentés kiírja.
    2. A legutóbbi teljes e2e benchmarkjelentés (``benchmark/reports/e2e-*.json``,
       ``all`` részhalmaz) összevetése a célértékekkel. A célok elmaradása
       nem buktatja a kaput, de korlátozásként a jelentésbe kerül.
    3. Jelentés: ``docs/release/alpha-gate-<dátum>.md`` és ``.json``.

Kilépési kód:
    0 – a kritikus kapu teljesül; 1 – nem teljesül.

Használat (a repository gyökeréből, a teszteszközök PATH-ján)::

    .venv/Scripts/python.exe scripts/release_gate.py
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
DESKTOP_TESTS = ROOT / "src" / "desktop" / "FCT.Tests" / "bin" / "Debug" / "net10.0-windows" / "FCT.Tests.exe"  # noqa: E501

#: Kritikus tesztcsoportok (név → pytest célok).
CRITICAL: dict[str, list[str]] = {
    "integritás (bizonyíték, hash, audit lánc, migráció, verify)": [
        "tests/unit/test_hashing.py", "tests/unit/test_ingest.py", "tests/unit/test_verify.py",
        "tests/unit/test_audit.py", "tests/unit/test_storage.py", "tests/unit/test_case.py",
        "tests/unit/test_assets_integrity.py"],
    "provenance (forráshivatkozás, kivágás-hash, export-manifest)": [
        "tests/unit/test_export.py", "tests/integration/test_m6_end_to_end.py",
        "tests/integration/test_m3_layout.py"],
    "offline (nincs hálózati modul, teljes lánc tiltott hálózattal)": [
        "tests/integration/test_m8_offline.py"],
    "XSS / CSV injection": [
        "tests/unit/test_export.py::test_html_is_escaped_self_contained_and_branded",
        "tests/unit/test_export.py::test_csv_formula_injection_and_bom"],
    "ismétlődő üzenetek (azonos „OK”, visszagörgetés)": [
        "tests/unit/test_reconstruction_align.py", "tests/integration/test_m5_reconstruction.py",
        "tests/unit/test_review.py::test_merge_and_split_identical_ok"],
    "kézi javítás (plan.md 15. elfogadási tesztek)": [
        "tests/unit/test_review.py", "tests/unit/test_ipc_worker.py"],
}

#: Célértékek (plan.md 10.; nem mért eredmények).
TARGETS = [
    ("CER (teljesen látott, nyers)", "text_fully_visible", "cer", "<", 0.02),
    ("Üzenet-recall (kiválasztott képkockák)", "recall_selected", "value", ">", 0.98),
    ("Irány", "direction_accuracy", "value", ">", 0.99),
    ("Téves összevonás", "false_merge_rate", "value", "<", 0.001),
    ("Sorrend", "order_accuracy", "value", ">", 0.99),
    ("Forráslefedettség", "provenance_coverage", "value", ">=", 1.0),
]


#: Kifejezetten engedélyezett, indokolt kihagyások (az ok szövegrészlete → indoklás).
#: Minden más kihagyás bukást jelent a kritikus kapuban.
ALLOWED_SKIPS = {
    "Szimbolikus link létrehozása nem engedélyezett":
        "Windows alatt symlink csak fejlesztői móddal / jogosultsággal hozható létre "
        "(rendszergazdai parancs tilos). Ugyanazt a védelmet a "
        "test_junction_parent_rejected (junction) lefedi.",
}


def run_pytest(targets: list[str]) -> tuple[bool, str, list[str]]:
    """Pytest futtatása; siker csak hiba és NEM engedélyezett kihagyás nélkül."""
    completed = subprocess.run(  # noqa: S603 - rögzített argumentumlista
        [PYTHON, "-m", "pytest", "-q", "-rs", *targets], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", check=False)
    lines = completed.stdout.strip().splitlines()
    summary = (lines or [""])[-1]
    skips = [line for line in lines if line.startswith("SKIPPED")]
    allowed = [line for line in skips if any(key in line for key in ALLOWED_SKIPS)]
    return completed.returncode == 0 and len(allowed) == len(skips), summary, allowed


def run_desktop() -> tuple[bool, str]:
    """A desktop tesztfuttató (IPC, nézetmodellek, kontraszt, DPI, smoke)."""
    if not DESKTOP_TESTS.is_file():
        return False, "FCT.Tests.exe nincs lefordítva"
    completed = subprocess.run([str(DESKTOP_TESTS)], cwd=ROOT, capture_output=True,  # noqa: S603
                               text=True, encoding="utf-8", check=False)
    summary = next((line for line in reversed(completed.stdout.splitlines())
                    if line.startswith("Összesen")), "nincs összegzés")
    ok = completed.returncode == 0 and re.search(r"kihagyva: 0\b", summary) is not None
    return ok, summary


def latest_benchmark() -> tuple[Path | None, dict | None]:  # type: ignore[type-arg]
    """A legutóbbi teljes (all) e2e benchmarkjelentés."""
    # Csak a Signal-jelentések (e2e-<dátum>): a gate célértékei a támogatott profilra vonatkoznak.
    reports = sorted((ROOT / "benchmark" / "reports").glob("e2e-2*.json"))
    for path in reversed(reports):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("split_run", "all") == "all" and "all" in data["aggregate"]:
            return path, data
    return None, None


def main() -> int:
    """Belépési pont."""
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    groups = []
    for name, targets in CRITICAL.items():
        print(f"[kritikus] {name} …", file=sys.stderr, flush=True)
        ok, summary, allowed = run_pytest(targets)
        groups.append({"group": name, "ok": ok, "summary": summary, "targets": targets,
                       "allowed_skips": allowed})
    print("[kritikus] desktop (IPC, nézetmodell, kontraszt, DPI, smoke) …", file=sys.stderr, flush=True)  # noqa: E501
    ok, summary = run_desktop()
    groups.append({"group": "desktop: IPC, felület, UI Automation smoke (forrásra ugrás, javítás, "
                            "export, újranyitás)", "ok": ok, "summary": summary,
                   "targets": [str(DESKTOP_TESTS.relative_to(ROOT))], "allowed_skips": []})
    critical_ok = all(g["ok"] for g in groups)
    bench_path, bench = latest_benchmark()
    targets = []
    if bench is not None:
        agg = bench["aggregate"]["all"]
        for label, key, field, op, limit in TARGETS:
            value = agg[key][field]
            met = value is not None and {"<": value < limit, ">": value > limit,
                                         ">=": value >= limit}[op]
            targets.append({"metric": label, "value": value, "target": f"{op} {limit}", "met": met,
                            "detail": agg[key]})
    date = datetime.now(UTC).strftime("%Y-%m-%d")
    report = {"date": date, "critical_ok": critical_ok, "groups": groups,
              "benchmark": str(bench_path.relative_to(ROOT)) if bench_path else None,
              "targets": targets}
    out = ROOT / "docs" / "release"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"alpha-gate-{date}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1)
                                                 + "\n", encoding="utf-8")
    lines = [f"# Alpha release gate – {date}", "",
             f"**Kritikus kapu: {'TELJESÜL' if critical_ok else 'NEM TELJESÜL'}** "
             "(minden kritikus teszt sikeres; kihagyás csak az indokolt engedélylista szerint).", "",  # noqa: E501
             "| Csoport | Eredmény | Összegzés |", "| --- | --- | --- |"]
    lines += [f"| {g['group']} | {'✔' if g['ok'] else '✖'} | {g['summary']} |" for g in groups]
    allowed = sorted({s for g in groups for s in g["allowed_skips"]})
    if allowed:
        lines += ["", "Engedélyezett, indokolt kihagyások (minden más kihagyás bukás):", ""]
        for skip in allowed:
            reason = next(v for k, v in ALLOWED_SKIPS.items() if k in skip)
            lines.append(f"- `{skip}` – {reason}")
    lines += ["", "## Célértékek (benchmark)", ""]
    if bench is None:
        lines.append("Nincs teljes e2e benchmarkjelentés – a célok nem értékelhetők.")
    else:
        lines += [f"Forrás: `{report['benchmark']}` (szintetikus felület – felső becslés).", "",
                  "| Mérőszám | Érték | Cél | Teljesül |", "| --- | --- | --- | --- |"]
        for t in targets:
            detail = t["detail"]
            counts = f" ({detail['k']}/{detail['n']})" if "k" in detail else (
                f" ({detail['char_errors']}/{detail['chars']})" if "chars" in detail else "")
            value = "–" if t["value"] is None else f"{t['value'] * 100:.2f}%{counts}"
            lines.append(f"| {t['metric']} | {value} | {t['target']} | {'✔' if t['met'] else '✖'} |")  # noqa: E501
        unmet = [t["metric"] for t in targets if not t["met"]]
        lines += ["", "Elmaradt célok (alpha korlátozásként jelölve): "
                  + (", ".join(unmet) if unmet else "nincs") + "."]
    lines += ["", "A gate a szintetikus Signal-szerű felületen mér; valódi felvételen mért "
              "pontosság nem állítható (docs/RELEASE.md).", ""]
    (out / f"alpha-gate-{date}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Kritikus kapu: {'TELJESÜL' if critical_ok else 'NEM TELJESÜL'} – docs/release/alpha-gate-{date}.md")  # noqa: E501
    return 0 if critical_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
