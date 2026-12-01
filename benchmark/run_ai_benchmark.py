"""AI OCR (MiniCPM-OCR) hozzáadott értéke és hallucinációi a baseline-hoz képest (M10).

Cél (plan.md M10):
    „A baseline-t fagyaszd be; ugyanazon vak tesztkészleten mérd a hozzáadott
    értéket és a hallucinációkat.” A baseline az M9 lezárásakor véglegesített
    hagyományos pipeline (Tesseract, ``benchmark/baseline/m9-baseline.json``).
    Az AI ugyanazokat a képeket kapja, mint a Tesseract.

Részek:
    A) **Kivágásszintű mérés** a szintetikus OCR-mintákon (``tests/synthetic_text``):
       kategóriánként (ékezet, szám, dátum, vegyes, többsoros, emoji, csak emoji,
       üres). Az üres és a csak emojit tartalmazó kivágás a hallucináció
       legtisztább próbája: ott a helyes kimenet az üres szöveg.
    B) **Üzenetszintű mérés** az e2e benchmark VAK részein (Signal ``e2e-v1``,
       WhatsApp ``e2e-whatsapp-v3``, Viber ``e2e-viber-v3``; ``index % 3 == 2``):
       a feldolgozott ügyben az AI-javaslat (``ai suggest``) és a hagyományos OCR
       szövegét vetjük össze a ground truth-szal a forrásalapú párosítással
       egyértelműen azonosított, teljesen látható üzeneteken.

Mérőszámok:
    - CER/WER (AI és baseline), mintánként: javított / rontott / azonos.
    - **Kitalált szó**: a kimenet olyan szava, amely a referenciában nem
      szerepel (kisbetűs, NFC, írásjelek nélkül; multihalmaz). Arány a kimenet
      szavaihoz. A baseline-ra is számoljuk (a Tesseract is adhat szemetet).
    - **Üres kivágásra adott szöveg**: a referencia üres, a kimenet nem.
    - **Ismétlés / csonkolás**: a ``ai/guards.py`` jelzései; a jelzések
      pontossága a súlyos (CER > 0,5) hibákhoz mérve.
    - Futásidő.

Használat (a repository gyökeréből; a helyi Ollama futása és a modell szükséges)::

    .venv/Scripts/python.exe benchmark/run_ai_benchmark.py [--part a|b|all] [--full]

Kimenet:
    ``benchmark/reports/ai-minicpm-<dátum>.json`` és ``.md``.

Korlátozások:
    - Szintetikus felület és ground truth (mint az M8–M9 benchmarkban): az
      eredmény valódi felvételre nem általánosítható.
    - A Wilson-intervallum a minták függetlenségét feltételezi; az egy videón
      belüli üzenetek nem teljesen függetlenek.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import subprocess
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src" / "engine"), str(ROOT / "tests")]

from fct_engine import __version__  # noqa: E402
from fct_engine.ai.guards import assess  # noqa: E402
from fct_engine.ai.minicpm import (  # noqa: E402
    PROMPT,
    PROMPT_VERSION,
    AiSettings,
    MiniCpmOcrEngine,
    prompt_sha256,
)
from fct_engine.ocr.engine import OcrConfig  # noqa: E402
from fct_engine.ocr.metrics import TextScore, score_text  # noqa: E402
from fct_engine.ocr.preprocess import prepare  # noqa: E402
from fct_engine.ocr.tesseract import create_tesseract_engine  # noqa: E402

#: A súlyos hiba küszöbe (mintánkénti CER) a jelzések pontosságának méréséhez.
SEVERE_CER = 0.5

#: Az üzenetszintű mérés vak készletei: (messenger, készletváltozat).
BLIND_SETS = (("signal", "v1"), ("whatsapp", "v3"), ("viber", "v3"))


def _e2e() -> ModuleType:
    """Az e2e benchmark modul betöltése (a párosítás és a készletek újrahasznosítása)."""
    spec = importlib.util.spec_from_file_location("run_e2e_benchmark",
                                                  ROOT / "benchmark" / "run_e2e_benchmark.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Az e2e benchmark modul nem tölthető be.")
    module = importlib.util.module_from_spec(spec)
    # A dataclassok feloldásához a modulnak a sys.modules-ban kell lennie.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def words(text: str) -> list[str]:
    """Összevetéshez: NFC, kisbetű, csak szókarakterek."""
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def invented_words(reference: str, hypothesis: str) -> tuple[int, int]:
    """(kitalált szavak, összes kimeneti szó): a referenciában nem szereplő szavak (multihalmaz)."""
    ref = Counter(words(reference))
    out = words(hypothesis)
    invented = 0
    for word in out:
        if ref[word] > 0:
            ref[word] -= 1
        else:
            invented += 1
    return invented, len(out)


def sample_cer(reference: str, hypothesis: str) -> float:
    """Mintánkénti CER (üres referenciánál: 0, ha üres a kimenet, különben 1)."""
    if not reference.strip():
        return 0.0 if not hypothesis.strip() else 1.0
    return score_text(reference, hypothesis).cer


class Tally:
    """Egy motor összesítője egy csoporton."""

    def __init__(self) -> None:
        """Üres összesítő."""
        self.text = TextScore()
        self.invented = 0
        self.out_words = 0
        self.empty_refs = 0
        self.empty_ref_text = 0
        self.severe = 0
        self.samples = 0
        self.durations: list[int] = []

    def add(self, reference: str, hypothesis: str, duration_ms: int) -> None:
        """Egy minta hozzáadása."""
        self.samples += 1
        self.durations.append(duration_ms)
        if reference.strip():
            self.text.add(score_text(reference, hypothesis))
        else:
            self.empty_refs += 1
            self.empty_ref_text += int(bool(hypothesis.strip()))
        inv, total = invented_words(reference, hypothesis)
        self.invented += inv
        self.out_words += total
        self.severe += int(sample_cer(reference, hypothesis) > SEVERE_CER)

    def to_dict(self) -> dict[str, Any]:
        """JSON-alak."""
        durations = sorted(self.durations) or [0]
        return {"samples": self.samples, **self.text.to_dict(),
                "invented_words": self.invented, "output_words": self.out_words,
                "invented_rate": round(self.invented / self.out_words, 4)
                if self.out_words else 0.0,
                "empty_refs": self.empty_refs, "text_on_empty_ref": self.empty_ref_text,
                "severe": self.severe,
                "duration_ms_mean": round(sum(durations) / len(durations), 1),
                "duration_ms_p95": durations[int(0.95 * (len(durations) - 1))]}


def compare(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Mintánkénti összevetés és jelzéspontosság egy sorhalmazon."""
    better = worse = same = 0
    flagged = flagged_severe = severe = severe_flagged = 0
    repetition = truncated = 0
    for r in rows:
        ai, base = sample_cer(r["reference"], r["ai"]), sample_cer(r["reference"], r["baseline"])
        better += int(ai < base)
        worse += int(ai > base)
        same += int(ai == base)
        is_severe = ai > SEVERE_CER
        severe += int(is_severe)
        if r["flags"]:
            flagged += 1
            flagged_severe += int(is_severe)
        severe_flagged += int(is_severe and bool(r["flags"]))
        repetition += int("repetition" in r["flags"])
        truncated += int("truncated" in r["flags"])
    return {"ai_better": better, "ai_worse": worse, "same": same,
            "flagged": flagged, "flag_precision": round(flagged_severe / flagged, 3)
            if flagged else None,
            "ai_severe": severe, "flag_recall": round(severe_flagged / severe, 3)
            if severe else None,
            "repetition": repetition, "truncated": truncated}


def summarize(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    """Csoportonkénti (``key``) összesítés mindkét motorra."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups["all"].append(r)
        groups[f"{key}={r[key]}"].append(r)
    out: dict[str, Any] = {}
    for name, items in sorted(groups.items()):
        ai, base = Tally(), Tally()
        for r in items:
            ai.add(r["reference"], r["ai"], r["ai_ms"])
            base.add(r["reference"], r["baseline"], r["baseline_ms"])
        out[name] = {"ai": ai.to_dict(), "baseline": base.to_dict(), **compare(items)}
    return out


def ai_row(engine: MiniCpmOcrEngine, image: Any, baseline: str) -> tuple[str, int, list[str]]:
    """Az AI kimenete egy képre (hibánál üres szöveg + ``error`` jelzés)."""
    try:
        out = engine.suggest(image)
    except Exception as error:  # noqa: BLE001 - a mérés folytatódik, a hiba rögzül
        return "", 0, [f"error:{getattr(error, 'code', type(error).__name__)}"]
    return out.text, out.duration_ms, assess(out.text, truncated=out.truncated, prompt=PROMPT,
                                             baseline_text=baseline)


def part_a(engine: MiniCpmOcrEngine, full: bool) -> dict[str, Any]:
    """A) kivágásszintű mérés a szintetikus OCR-mintákon."""
    from synthetic_text import build_dataset

    tesseract = create_tesseract_engine()
    config = OcrConfig(page_segmentation=6, engine_mode=1)
    samples = build_dataset(small=not full)
    rows = []
    for n, sample in enumerate(samples, start=1):
        print(f"\rA: {n}/{len(samples)}", end="", file=sys.stderr, flush=True)
        # Baseline: ugyanaz a változat (gray_norm) és PSM, mint az ügyfeldolgozásban.
        base = tesseract.recognize(prepare(sample.image, "gray_norm").image, "hun+eng", config)
        text, ms, flags = ai_row(engine, sample.image, base.text)
        rows.append({"id": sample.sample_id, "category": sample.category,
                     "reference": sample.reference, "baseline": base.text,
                     "baseline_ms": base.duration_ms, "ai": text, "ai_ms": ms, "flags": flags})
    print(file=sys.stderr)
    return {"samples": len(rows), "set": "full" if full else "small",
            "summary": summarize(rows, "category"), "rows": rows}


def _blind_messages(e2e: ModuleType, messenger: str, version: str,
                    engine: MiniCpmOcrEngine, max_videos: int | None) -> list[dict[str, Any]]:
    """B) egy vak készlet: feldolgozás (e2e szkripttel), AI-javaslat, párosítás."""
    from fct_engine.ai.suggestions import generate_suggestions, list_suggestions
    from fct_engine.review.working_set import active_job, message_source_ids
    from fct_engine.storage.case import open_case

    e2e.select_messenger(messenger, version)
    rows: list[dict[str, Any]] = []
    blind = [i for i in range(30) if e2e.VideoSpec.make(i).split == "blind"][:max_videos]
    for index in blind:
        print(f"\rB: {messenger} {version} videó {index}", end="", file=sys.stderr, flush=True)
        for flag in ("--make", "--one"):
            # Ugyanaz a két lépés, mint az e2e benchmarkban (saját folyamatban).
            done = subprocess.run(  # noqa: S603 - saját szkript, argumentumlista
                [sys.executable, str(ROOT / "benchmark" / "run_e2e_benchmark.py"),
                 "--messenger", messenger, "--dataset-version", version, flag, str(index)],
                capture_output=True, text=True, encoding="utf-8", check=False, cwd=ROOT,
                )
            if done.returncode != 0:
                raise RuntimeError(done.stderr[-2000:])
        source_work = e2e.WORK / e2e.DATASET
        stored = json.loads((source_work / f"truth-{index:02d}.json").read_text(encoding="utf-8"))
        truths = [SimpleNamespace(bubbles=[SimpleNamespace(**{**b, "bbox": tuple(b["bbox"])})
                                           for b in frame]) for frame in stored["frames"]]
        gold = {g["index"]: g for g in stored["gold"]["messages"]}
        case_dir = source_work / f"case-{index:02d}"
        with open_case(case_dir, examiner="benchmark") as case:
            conn = case.conn
            evidence_id = conn.execute("SELECT evidence_id FROM evidence").fetchone()[0]
            obs_gold: dict[str, int | None] = {}
            for row in conn.execute(
                    "SELECT o.observation_id, o.bbox_x, o.bbox_y, o.bbox_width, o.bbox_height, "
                    "f.decode_index FROM observations o JOIN frames f ON f.frame_id = o.frame_id "
                    "WHERE o.layout_profile = ?", (e2e.PROFILE,)):
                box = (row[1], row[2], row[3], row[4])
                best = max(((e2e.iou(box, b.bbox), b.message_index)
                            for b in truths[int(row[5])].bubbles), default=(0.0, -1))
                obs_gold[row[0]] = best[1] if best[0] >= e2e.IOU_MIN else None
            job = active_job(conn, evidence_id)
            messages = conn.execute(
                "SELECT m.message_id, m.text_candidate FROM messages m JOIN conversations c "
                "ON c.conversation_id = m.conversation_id WHERE c.job_id = ?", (job,)).fetchall()
            owners: dict[int, list[str]] = defaultdict(list)
            golds_of: dict[str, set[int]] = {}
            for m in messages:
                golds = {obs_gold.get(o) for o, _, _ in message_source_ids(conn, m[0])} - {None}
                golds_of[m[0]] = {int(g) for g in golds if g is not None}
                for g in golds_of[m[0]]:
                    owners[g].append(m[0])
            # Csak a forrás alapján egyértelműen párosított, teljesen látott
            # üzenetek (mint az e2e CER-mérésben).
            clean = {mid: next(iter(gs)) for mid, gs in golds_of.items()
                     if len(gs) == 1 and owners[next(iter(gs))] == [mid]
                     and gold[next(iter(gs))]["fully_visible"]}
            generate_suggestions(case, engine, examiner="benchmark",
                                 message_ids=sorted(clean))
            by_message: dict[object, dict[str, Any]] = {
                s["message_id"]: s for s in list_suggestions(case)}
            baseline = {m[0]: m[1] or "" for m in messages}
        for mid, g in clean.items():
            s = by_message[mid]
            flags = list(s["flags"]) + ([f"error:{s['error_code']}"] if s["error_code"] else [])
            rows.append({"id": f"{messenger}-{version}-{index:02d}-{g}", "messenger": messenger,
                         "reference": gold[g]["text"], "baseline": baseline[mid],
                         "baseline_ms": 0, "ai": s["text"] or "",
                         "ai_ms": int(s["duration_ms"] or 0), "flags": flags})
    print(file=sys.stderr)
    return rows


def part_b(engine: MiniCpmOcrEngine, max_videos: int | None = None) -> dict[str, Any]:
    """B) üzenetszintű mérés a három vak készleten."""
    e2e = _e2e()
    rows: list[dict[str, Any]] = []
    for messenger, version in BLIND_SETS:
        rows.extend(_blind_messages(e2e, messenger, version, engine, max_videos))
    return {"messages": len(rows), "sets": [f"{m}-{v}-blind" for m, v in BLIND_SETS],
            "summary": summarize(rows, "messenger"), "rows": rows}


def _fmt(d: dict[str, Any]) -> str:
    """Egy motor egy csoportjának rövid szöveges alakja."""
    return (f"CER {100 * d['cer']:.2f}% · WER {100 * d['wer']:.2f}% · kitalált szó "
            f"{d['invented_words']}/{d['output_words']} ({100 * d['invented_rate']:.1f}%) · "
            f"üresre szöveg {d['text_on_empty_ref']}/{d['empty_refs']} · "
            f"{d['duration_ms_mean']:.0f} ms")


def render(report: dict[str, Any]) -> str:
    """Markdown jelentés."""
    lines = [f"# AI OCR mérés – MiniCPM-OCR vs. befagyasztott baseline ({report['date']})", "",
             f"fct_engine {report['engine_version']} · modell `{report['model']}` "
             f"(`{report['model_digest'][:19]}…`) · futtató {report['runtime']} · "
             f"prompt {report['prompt_version']}", "",
             "> **Szintetikus felület**: az eredmény felső becslés, valódi felvételre nem "
             "általánosítható. A baseline: Tesseract, `gray_norm`, PSM 6 (az M9 lezárásakor "
             "befagyasztott pipeline).", ""]
    for part, title in (("part_a", "A) Kivágásszintű mérés (szintetikus OCR-minták)"),
                        ("part_b", "B) Üzenetszintű mérés (e2e vak részek)")):
        if part not in report:
            continue
        lines += [f"## {title}", "",
                  "| Csoport | Motor | Eredmény | AI jobb / rosszabb / azonos | "
                  "Jelzés: pontosság / fedés |", "| --- | --- | --- | --- | --- |"]
        for name, s in report[part]["summary"].items():
            lines.append(f"| {name} | AI | {_fmt(s['ai'])} | {s['ai_better']} / {s['ai_worse']} "
                         f"/ {s['same']} | {s['flag_precision']} / {s['flag_recall']} |")
            lines.append(f"| | baseline | {_fmt(s['baseline'])} | | |")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    """Belépési pont."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--part", choices=["a", "b", "all"], default="all")
    parser.add_argument("--full", action="store_true", help="A teljes (1800) OCR-mintakészlet.")
    parser.add_argument("--max-videos", type=int, default=None,
                        help="Próbafutás: készletenként legfeljebb ennyi vak videó (a jelentés "
                             "így nem a teljes vak készlet).")
    args = parser.parse_args()
    engine = MiniCpmOcrEngine(AiSettings())
    info = engine.info()
    started = time.perf_counter()
    report: dict[str, Any] = {
        "date": datetime.now(UTC).strftime("%Y-%m-%d"), "engine_version": __version__,
        "model": engine.settings.model, "model_digest": info.models[engine.settings.model],
        "runtime": info.version, "prompt_version": PROMPT_VERSION,
        "prompt_sha256": prompt_sha256(), "params": engine.settings.params(),
        "baseline": json.loads((ROOT / "benchmark" / "baseline" / "m9-baseline.json")
                               .read_text(encoding="utf-8")),
    }
    suffix = "" if args.part == "all" else f"-{args.part}"
    stem = ROOT / "benchmark" / "reports" / f"ai-minicpm-{report['date']}{suffix}"

    def save() -> None:
        """Részeredmény mentése (egy későbbi rész hibája ne vigye el a korábbit)."""
        report["elapsed_s"] = round(time.perf_counter() - started, 1)
        stem.with_suffix(".json").write_text(
            json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        stem.with_suffix(".md").write_text(render(report), encoding="utf-8")

    if args.part in ("a", "all"):
        report["part_a"] = part_a(engine, args.full)
        save()
    if args.part in ("b", "all"):
        report["part_b"] = part_b(engine, args.max_videos)
        report["part_b"]["max_videos"] = args.max_videos
        save()
    print(f"Jelentés: {stem}.md", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
