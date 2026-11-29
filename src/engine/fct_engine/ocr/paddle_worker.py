"""PaddleOCR munkafolyamat (külön virtuális környezetben futó, önálló szkript).

Cél:
    A PaddleOCR-t (PP-OCRv6) a fő motor környezetétől elkülönítve futtatni:
    a PaddleOCR nagy és ütköző függőségeket hoz (pl. ``opencv-contrib-python``),
    ezért a motor nem importálja, hanem ezt a szkriptet indítja a
    ``.venv-paddle`` értelmezőjével (lásd ``ocr/paddle_engine.py``).

Protokoll (UTF-8 JSON Lines, stdin → stdout):
    - indításkor egy sor: ``{"ready": true, "paddleocr": "...", "paddle": "..."}``;
    - kérés: ``{"id": <int>, "png_b64": "<base64>"}``;
    - válasz: ``{"id": <int>, "lines": [{"text", "box": [x, y, w, h], "score"}],
      "duration_ms": <int>, "peak_working_set_mb": <float|null>}`` vagy
      ``{"id": <int>, "error": "<típus>"}``;
    - üres sor vagy EOF: kilépés; a stderr csak diagnosztika.

Offline működés:
    Csak a parancssorban megadott helyi modellmappákat használja; a
    modellforrás-ellenőrzést a hívó kikapcsolja, és a hálózatot elérhetetlen
    proxyval zárja ki. Modellt nem tölt le.

Korlátozások:
    Ez a fájl a ``.venv-paddle`` környezetben fut, ezért nem importálhat
    ``fct_engine`` modult; csak a standard könyvtárat, a NumPy-t és a
    PaddleOCR-t használja. A folyamatcsalád memória-méréséhez a rögzített
    függőségű ``psutil`` csomagot használja. A oneDNN gyorsítás ki van kapcsolva: Windows CPU-n
    a PaddlePaddle 3.3.1 oneDNN-útvonala a PP-OCRv6 modellen hibával leáll
    (M4 mérés), ezért a futás lassabb, de helyes.
"""

from __future__ import annotations

import argparse
import base64
import importlib.metadata
import json
import os
import sys
import time
from typing import Any


def _emit(message: dict[str, Any]) -> None:
    """Egy JSON sor kiírása a stdout-ra (azonnali ürítéssel)."""
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _lines(result: Any) -> list[dict[str, Any]]:
    """A PaddleOCR eredményéből sorlista (szöveg, befoglaló, pontszám)."""
    out: list[dict[str, Any]] = []
    texts = result["rec_texts"]
    scores = result["rec_scores"]
    boxes = result["rec_boxes"]
    for text, score, box in zip(texts, scores, boxes, strict=True):
        x0, y0, x1, y1 = (int(v) for v in box)
        out.append({"text": str(text), "box": [x0, y0, x1 - x0, y1 - y0], "score": float(score)})
    return out


def _peak_working_set_mb() -> float | None:
    """A munkafolyamat és alfolyamatai csúcs-munkakészletének összege MiB-ban."""
    import psutil  # type: ignore[import-untyped]  # Csak a külön Paddle-környezet tartalmazza.

    processes = [psutil.Process(os.getpid())]
    processes.extend(processes[0].children(recursive=True))
    peaks: list[int] = []
    for process in processes:
        try:
            peak = getattr(process.memory_info(), "peak_wset", None)
            if isinstance(peak, int):
                peaks.append(peak)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    return round(sum(peaks) / 2**20, 1) if peaks else None


def main() -> int:
    """Belépési pont: modellek betöltése, majd kérés–válasz ciklus."""
    parser = argparse.ArgumentParser(description="FCT PaddleOCR munkafolyamat")
    parser.add_argument("--det-dir", required=True)
    parser.add_argument("--rec-dir", required=True)
    parser.add_argument("--det-name", default="PP-OCRv6_medium_det")
    parser.add_argument("--rec-name", default="PP-OCRv6_medium_rec")
    args = parser.parse_args()

    import cv2
    import numpy as np
    from paddleocr import PaddleOCR  # type: ignore[import-not-found]  # Csak a külön környezetben van.

    ocr = PaddleOCR(
        text_detection_model_name=args.det_name, text_detection_model_dir=args.det_dir,
        text_recognition_model_name=args.rec_name, text_recognition_model_dir=args.rec_dir,
        use_doc_orientation_classify=False, use_doc_unwarping=False,
        use_textline_orientation=False, device="cpu", enable_mkldnn=False,
    )
    _emit({"ready": True, "paddleocr": importlib.metadata.version("paddleocr"),
           "paddle": importlib.metadata.version("paddlepaddle")})
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            break
        request = json.loads(raw)
        rid = request.get("id")
        try:
            data = np.frombuffer(base64.b64decode(request["png_b64"]), np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("png_decode_failed")
            started = time.perf_counter()
            results = ocr.predict(image)
            lines = _lines(results[0]) if results else []
            _emit({"id": rid, "lines": lines,
                   "duration_ms": round((time.perf_counter() - started) * 1000),
                   "peak_working_set_mb": _peak_working_set_mb()})
        except (ValueError, KeyError, RuntimeError, NotImplementedError) as exc:
            # Egyetlen kép hibája nem állítja le a folyamatot; a hívó rögzíti.
            _emit({"id": rid, "error": type(exc).__name__, "detail": str(exc)[:200]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
