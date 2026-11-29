# Benchmark

`manifest/` – tesztkészlet-leírók; `ground_truth/` – annotált elvárt eredmények; `reports/` – mérési jelentések. Követelmények: plan.md 10. szakasz (kezdetben 30 szintetikus videó, ≥300 annotált üzenet; tuning és vak teszt videónként szétválasztva). Kizárólag mesterséges vagy jogszerűen anonimizált adat.

Az M4 OCR-motorok összevetése a repository gyökeréből futtatható. A Tesseract
alapértelmezett; a PaddleOCR-hez külön, rögzített `.venv-paddle` környezet és
helyi modellek szükségesek (nincs futásidejű modellletöltés):

```powershell
$env:FCT_TESSDATA = "$PWD\models\tessdata"
$env:FCT_PADDLE_PYTHON = "$PWD\.venv-paddle\Scripts\python.exe"
$env:FCT_PADDLE_MODELS = "$PWD\models\paddleocr\official_models"
.\.venv\Scripts\python.exe benchmark\run_ocr_benchmark.py --engine tesseract --variants gray_norm
.\.venv\Scripts\python.exe benchmark\run_ocr_benchmark.py --engine paddleocr --variants gray_norm
```

`--small` a gyors, szűkített összevetéshez használható. A benchmarkjelentés
motorverziót, modellhash-t, kategóriánkénti CER/WER-t, ékezet- és kitalált
szöveg számlálókat, futásidőt és Windows alatti munkakészletet tartalmaz.
Valódi messenger-felvételen mért validáció csak M8-ban készülhet.
