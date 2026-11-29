"""OCR-összevetés futtatása szintetikus ground truth-on (M4, plan.md 14. szakasz).

Cél:
    Ugyanazon mintákon motoronként és előfeldolgozási változatonként mérni:
    CER/WER (nyers és normalizált), ékezet-pontosság, számok, dátumok, emoji,
    üres találat, futásidő, csúcsmemória, motorverzió és konfiguráció; a
    hibák kategóriája szerint is (nem csak átlag).

Használat (a repository gyökeréből)::

    .venv/Scripts/python.exe benchmark/run_ocr_benchmark.py [--small] [--engine paddleocr]

Kimenet:
    ``benchmark/reports/ocr-<dátum>[-paddleocr][-small].json`` és ``.md``.

Korlátozások:
    - Szintetikus minták Windows rendszerbetűkkel (lásd tests/synthetic_text.py);
      valós felvételek eredménye eltérhet (M8).
    - A PaddleOCR helyi, külön környezetet és modelleket igényel
      (``FCT_PADDLE_PYTHON``, ``FCT_PADDLE_MODELS``); hálózatot nem használ.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src" / "engine"), str(ROOT / "tests")]

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from fct_engine.ocr.engine import OcrConfig  # noqa: E402
from fct_engine.ocr.metrics import TextScore, score_text  # noqa: E402
from fct_engine.ocr.paddle_engine import PaddleEngine, create_paddle_engine  # noqa: E402
from fct_engine.ocr.preprocess import VARIANTS, prepare  # noqa: E402
from fct_engine.ocr.tesseract import TesseractEngine, create_tesseract_engine  # noqa: E402
from synthetic_text import OcrSample, build_dataset, fonts_available  # noqa: E402

#: A mért nyelvkombináció.
LANGUAGES = "hun+eng"


def peak_working_set_mb(engine: TesseractEngine | PaddleEngine,
                        image: np.ndarray) -> float | None:
    """A kiválasztott motor munkafolyamatának csúcs-munkakészlete MiB-ban.

    A tartós PaddleOCR-folyamat memóriáját a PID alapján olvassuk ki. A
    Tesseract minden felismeréshez külön folyamatot indít, ezért arra egy
    reprezentatív mintán külön mérést futtatunk. A mérés csak Windows-on érhető
    el, és nem része az OCR eredményének vagy az ügyadatoknak.
    """
    if sys.platform != "win32":
        return None
    import ctypes.wintypes as w

    class Pmc(ctypes.Structure):
        """A Windows ``PROCESS_MEMORY_COUNTERS`` szerkezetének mezői."""

        _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("a", ctypes.c_size_t),
                    ("b", ctypes.c_size_t), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Pmc), w.DWORD]
    psapi.GetProcessMemoryInfo.restype = w.BOOL
    if isinstance(engine, PaddleEngine):
        return engine.peak_working_set_mb
    ok, png = cv2.imencode(".png", image)
    args = engine._base_args() + ["stdin", "stdout", "-l", LANGUAGES, "--psm", "6",  # noqa: SLF001
                                  "-c", "tessedit_create_tsv=1"]
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,  # noqa: S603
                            stderr=subprocess.PIPE, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    proc.communicate(np.asarray(png).tobytes(), timeout=60)
    pmc = Pmc()
    pmc.cb = ctypes.sizeof(Pmc)
    handle = int(proc._handle)  # noqa: SLF001 - csak mérés, Windows-specifikus
    if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
        return None
    return round(pmc.PeakWorkingSetSize / 2**20, 1)


def run(samples: list[OcrSample], variants: list[str], workers: int,
        engine_name: str = "tesseract") -> dict[str, object]:
    """A kiválasztott motor mérése; a nyers eredményeket és összesítéseket adja vissza."""
    if engine_name == "paddleocr":
        engine: TesseractEngine | PaddleEngine = create_paddle_engine()
        effective_workers = 1
    elif engine_name == "tesseract":
        engine = create_tesseract_engine()
        effective_workers = workers
    else:
        raise ValueError(f"Ismeretlen OCR-motor: {engine_name}")
    info = engine.info(LANGUAGES)
    config = OcrConfig(page_segmentation=6, engine_mode=1)
    jobs = [(s, v) for v in variants for s in samples]

    def one(job: tuple[OcrSample, str]) -> dict[str, object]:
        """Egy minta egy változattal."""
        sample, variant = job
        prepared = prepare(sample.image, variant)
        result = engine.recognize(prepared.image, LANGUAGES, config)
        return {"id": sample.sample_id, "variant": variant, "category": sample.category,
                "style": sample.style, "font": sample.font, "size": sample.size_px,
                "degraded": sample.degraded, "reference": sample.reference,
                "hypothesis": result.text, "confidence": result.confidence,
                "duration_ms": result.duration_ms}

    try:
        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            rows = list(pool.map(one, jobs))
        elapsed = time.perf_counter() - started
        probe = max(samples, key=lambda s: s.image.size).image
        peak_memory = peak_working_set_mb(engine, probe)
    finally:
        if isinstance(engine, PaddleEngine):
            engine.close()

    groups: dict[str, dict[str, TextScore]] = defaultdict(lambda: defaultdict(TextScore))
    norm: dict[str, TextScore] = defaultdict(TextScore)
    durations: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        variant = str(row["variant"])
        raw = score_text(str(row["reference"]), str(row["hypothesis"]))
        norm[variant].add(score_text(str(row["reference"]), str(row["hypothesis"]),
                                     normalized=True))
        durations[variant].append(int(row["duration_ms"]))  # type: ignore[arg-type]
        for key in ("all", f"category={row['category']}", f"style={row['style']}",
                    f"size={row['size']}", f"degraded={row['degraded']}", f"font={row['font']}"):
            groups[variant][key].add(raw)
    summary = {
        v: {"raw": {k: s.to_dict() for k, s in sorted(groups[v].items())},
            "normalized_all": norm[v].to_dict(),
            "duration_ms": {"mean": round(statistics.mean(durations[v]), 1),
                            "p95": sorted(durations[v])[int(0.95 * (len(durations[v]) - 1))]}}
        for v in variants
    }
    return {
        "generated_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "engine": {"name": info.engine, "version": info.version, "models": info.models,
                   "languages": LANGUAGES, "psm": config.page_segmentation,
                   "oem": config.engine_mode, "workers": effective_workers},
        "samples": len(samples), "variants": variants, "elapsed_s": round(elapsed, 1),
        "peak_working_set_mb": peak_memory,
        "summary": summary, "rows": rows,
    }


def markdown(report: dict[str, object]) -> str:
    """Emberi olvasásra szánt összefoglaló (számláló/nevező, kategóriák)."""
    eng = report["engine"]
    if not isinstance(eng, dict):
        raise TypeError("engine")
    lines = [
        f"# OCR-összevetés – {report['generated_utc']}",
        "",
        f"Motor: **{eng['name']} {eng['version']}**, nyelvek `{eng['languages']}`, "
        f"PSM {eng['psm']}, OEM {eng['oem']}, {eng['workers']} worker. "
        f"Minták: {report['samples']}, futásidő: {report['elapsed_s']} s, "
        f"Motor csúcs-munkakészlete: {report['peak_working_set_mb']} MiB.",
        "",
        "Modell-lenyomatok: " + ", ".join(f"`{k}` {v[:16]}…" for k, v in eng["models"].items()),
        "",
        "Szintetikus minták Windows-betűkkel; valós felvételen eltérhet (lásd docs/OCR.md).",
        "",
        "## Változatok (nyers, NFC)",
        "",
        "| Változat | CER | hibás kar. / össz. | WER | ékezet helyes / össz. | pontos egyezés | "
        "üresnél kitalált szöveg | átl. idő (ms) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    summary = report["summary"]
    if not isinstance(summary, dict):
        raise TypeError("summary")
    for variant, data in summary.items():
        a = data["raw"]["all"]
        lines.append(
            f"| `{variant}` | {a['cer']:.2%} | {a['char_errors']} / {a['chars']} | "
            f"{a['wer']:.2%} | {a['accented_correct']} / {a['accented']} | "
            f"{a['exact_match']} / {a['samples']} | {a['empty_violations']} / "
            f"{a['empty_expected']} | {data['duration_ms']['mean']} |")
    lines += ["", "## Kategóriák változatonként (CER, nyers)", ""]
    keys = sorted({k for d in summary.values() for k in d["raw"] if k != "all"})
    lines.append("| Csoport | " + " | ".join(f"`{v}`" for v in summary) + " |")
    lines.append("| --- |" + " --- |" * len(summary))
    for key in keys:
        cells = []
        for data in summary.values():
            s = data["raw"][key]
            cells.append(f"{s['cer']:.2%} ({s['char_errors']}/{s['chars']})" if s["chars"]
                         else f"kitalált: {s['empty_violations']}/{s['empty_expected']}")
        lines.append(f"| {key} | " + " | ".join(cells) + " |")
    lines += ["", "## Hibakategóriák (karakterszint, nyers)", ""]
    cats = sorted({c for d in summary.values() for c in d["raw"]["all"]["categories"]})
    lines.append("| Kategória | " + " | ".join(f"`{v}`" for v in summary) + " |")
    lines.append("| --- |" + " --- |" * len(summary))
    for cat in cats:
        lines.append(f"| {cat} | " + " | ".join(
            str(d["raw"]["all"]["categories"].get(cat, 0)) for d in summary.values()) + " |")
    lines += ["", "## Normalizált összevetés (gondolatjel, idézőjel, szóköz egységesítve)", "",
              "| Változat | CER | WER |", "| --- | --- | --- |"]
    for variant, data in summary.items():
        n = data["normalized_all"]
        lines.append(f"| `{variant}` | {n['cer']:.2%} | {n['wer']:.2%} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    """Belépési pont."""
    parser = argparse.ArgumentParser(description="FCT OCR-összevetés (szintetikus)")
    parser.add_argument("--small", action="store_true", help="Kicsinyített mintakészlet.")
    parser.add_argument("--engine", choices=["tesseract", "paddleocr"], default="tesseract",
                        help="OCR-motor (PaddleOCR-hez helyi környezet és modellek szükségesek).")
    parser.add_argument("--variants", default=",".join(VARIANTS))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--out", default=str(ROOT / "benchmark" / "reports"))
    args = parser.parse_args()
    if not fonts_available():
        print("Hiányzó rendszerbetűk; a benchmark nem futtatható.", file=sys.stderr)
        return 4
    report = run(build_dataset(small=args.small), args.variants.split(","), args.workers,
                 engine_name=args.engine)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    suffix = "-paddleocr" if args.engine == "paddleocr" else ""
    stem = f"ocr-{datetime.now(UTC):%Y-%m-%d}{suffix}" + ("-small" if args.small else "")
    (out / f"{stem}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                      encoding="utf-8")
    (out / f"{stem}.md").write_text(markdown(report), encoding="utf-8")
    print(f"Jelentés: {out / (stem + '.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
