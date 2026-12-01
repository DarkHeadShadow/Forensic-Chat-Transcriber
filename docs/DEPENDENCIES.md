# Függőségek

Állapot: M8, 2026-11-30.

## Fejlesztői környezet (telepítve, jóváhagyással)

| Komponens | Verzió / hely | Megjegyzés |
| --- | --- | --- |
| Python | 3.13.15, workspace `.venv` | A terv 3.12-t jelölt; a gépen nincs, a 3.13 jóváhagyva. |
| Fejlesztői csomagok | `src/engine/requirements-dev.lock` | pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, **Pillow 13.0.0** (MIT-CMU; M4: TrueType, magyar ékezetes tesztszöveg) és függőségeik; csak a `.venv`-ben. |
| PaddleOCR-környezet | `src/engine/requirements-paddle.lock`, külön `.venv-paddle` | Python 3.13.15, PaddleOCR 3.7.0, PaddlePaddle 3.3.1; CPU, kizárólag helyi modellekkel. Az OpenCV-függőségütközés miatt nem telepíthető a fő `.venv`-be. |
| .NET SDK | 10.0.404 | M7-től használjuk (WPF, net10.0-windows). **NuGet csomag nincs**: a `src/desktop/NuGet.config` minden forrást töröl, a fordítás hálózat nélkül fut; a CLI telemetriát a `scripts/test.ps1` kikapcsolja (`DOTNET_CLI_TELEMETRY_OPTOUT=1`). |
| FFmpeg / ffprobe | 9.0.2 essentials build (gyan.dev), winget `Gyan.FFmpeg.Essentials`, felhasználói hatókör | A winget a telepítő hash-ét ellenőrizte. **Licenc: GPL-3.0** – lásd lent. |
| Tesseract | 5.5.3.20260724, `C:\Program Files\Tesseract-OCR\` | Előzetesen telepítve; nincs a PATH-on, a `doctor` és az `FCT_TESSERACT` kezeli. |
| Tesseract nyelvi adatok | `models/tessdata/` (Gitből kizárva), `FCT_TESSDATA` | A rendszermappa írása admin jogot igényelne, ezt a terv tiltja. |

### Tesseract nyelvi adatok (tessdata_fast)

| Fájl | Forrás | SHA-256 |
| --- | --- | --- |
| `eng.traineddata` | a Tesseract telepítés másolata | `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2` |
| `osd.traineddata` | a Tesseract telepítés másolata | `9cf5d576fcc47564f11265841e5ca839001e7e6f38ff7f7aacf46d15a96b00ff` |
| `hun.traineddata` | `github.com/tesseract-ocr/tessdata_fast` (main), letöltve 2026-11-29 | `35067e7cfe102dcdc953f9a758fdfaa6296b17a1ee6d874ee780fa306430b9fb` |

A telepített `eng` mérete (4 113 088 bájt) a `tessdata_fast` változatnak felel meg, ezért a `hun` is abból származik. A `tessdata_best` összevetése M4 feladat (CER mérés).

## Futásidejű függőségek

| Csomag | Verzió | Licenc | Szerep |
| --- | --- | --- | --- |
| av (PyAV) | 19.0.2 | BSD-3-Clause | PTS-helyes dekódolás (M2). **Külön telepítendő, nem része a csomagnak** (ADR 0005, docs/COMPONENTS.md) |
| numpy | 2.5.5 | BSD-3-Clause (+ beágyazott 0BSD/MIT/Zlib/CC0) | képtömbök |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | képmetrikák, PNG kódolás |

Külső program: ffprobe (ingest). A PyAV wheel saját, beépített FFmpeg-et tartalmaz (FFmpeg 9.0.2); a dekódolás nem a rendszer FFmpeg-jét használja.

**M8 licencvizsgálat (2026-11-30, `scripts/generate_sbom.py`):**
- **A PyAV beépített FFmpeg-je** saját bevallása szerint „LGPL version 3 or later” (`--enable-version3`, `--enable-gpl` nélkül). A build-konfigurációban viszont szerepel az `--enable-libx264` és az `--enable-libx265` (GPL-es könyvtárak).
  - Ez ellentmondás. A terjesztés előtt emberi (jogi) felülvizsgálat dönti el, hogy a wheel ténylegesen tartalmaz-e GPL-es kódot.
  - Az FCT csak dekódol; kódolót nem használ.
- **A rendszer-FFmpeg/ffprobe** (gyan.dev „essentials”) GPL-3.0. Az alpha csomagban **nincs benne**: a célgépen előfeltétel, illetve LGPL build vagy jogi döntés szükséges.
- A teljes jegyzék: [THIRD_PARTY.md](THIRD_PARTY.md), SBOM: [sbom/fct-sbom.cdx.json](sbom/fct-sbom.cdx.json).

## OCR-motorok (M4)

| Motor | Állapot |
| --- | --- |
| Tesseract 5.5.3 (LSTM, `tessdata_fast` hun+eng) | **Használatban** (baseline). Helyi, hálózat nélküli; a modell-lenyomatok a profilban rögzítve. |
| Windows OCR | **Kizárva:** a gépen csak `en-US` felismerő nyelv érhető el (lekérdezve 2026-11-29); a magyar támogatás nem igazolható (plan.md 14.). |
| PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 | M4-ben telepítve és valódi modellen próbálva, külön `.venv-paddle` környezetben. A PP-OCRv6 medium detektáló és felismerő modellek kizárólag helyi mappából tölthetők be; a forrásellenőrzés tiltva, a hálózat elérhetetlen proxyval korlátozva. |
| MiniCPM-OCR (GGUF, Q4_K_M) a helyi Ollamán | **M10, opcionális AI** (docs/AI.md, ADR 0004). Nem része az FCT csomagnak, és az FCT nem tölti le. A modell (`hf.co/openbmb/MiniCPM-OCR-1.0-gguf:latest`, lenyomat `1e5957df…`) és az Ollama 0.40.17 már telepítve volt. Az FCT csak loopback címen éri el. A `E:\Projectek\MINICPM_OCR_HUN` projektet csak olvasva vizsgáltuk, nem módosítottuk. |

A Windows rendszerbetűket (Segoe UI, Arial, Calibri, Tahoma, Verdana, Segoe UI Emoji) csak a tesztek használják, helyben, szintetikus képek rajzolásához; nem kerülnek terjesztésre.

## Licencjelöltek (ellenőrizendő kiadás előtt)

| Komponens | Licenc (várható) | Megjegyzés |
| --- | --- | --- |
| Tesseract | Apache-2.0 | nyelvi adatok: Apache-2.0 |
| FFmpeg | LGPL-2.1+ / GPL build-től függően | **A jelenlegi fejlesztői build GPL-3.0.** Terjesztéshez LGPL build (pl. BtbN „lgpl” változat) vagy kifejezett licencdöntés kell – M8. |
| PyAV | BSD-3-Clause | az FFmpeg licencét örökli a bináris |
| OpenCV | Apache-2.0 | `opencv-python-headless` javasolt (M2) |
| NumPy / Pillow | BSD / MIT-CMU (HPND) | M2 |
| PaddleOCR | Apache-2.0 | csak összehasonlító jelölt, M4 |

### PaddleOCR izolált környezet

Hálózati telepítés csak külön jóváhagyással végezhető. A függőségek a fő
`.venv`-től elkülönítve települnek:

```powershell
py -3.13 -m venv .venv-paddle
.\.venv-paddle\Scripts\python.exe -m pip install -r src\engine\requirements-paddle.lock
$env:FCT_PADDLE_PYTHON = "$PWD\.venv-paddle\Scripts\python.exe"
$env:FCT_PADDLE_MODELS = "$PWD\models\paddleocr\official_models"
```

Helyi modell szerepek és összetett lenyomatok (SHA-256 az `inference.pdiparams`,
`inference.json` és `inference.yml` fájlhash-einek ASCII `+` összefűzéséről):

| Szerep | Mappa | Összetett SHA-256 |
| --- | --- | --- |
| det | `PP-OCRv6_medium_det` | `77e3b941cbac96251ba41c8c2b490cd9e535b9499cad487f26fd023603510641` |
| rec | `PP-OCRv6_medium_rec` | `f80da2e8ecf0f12e10047793b5048b20c690d83b86fc594391fc195d43f7c5e2` |

A modellek Apache-2.0 licencű PaddleOCR kártyákról származnak; az eredeti
modellfájlok a `models/` Git-ignore szabálya alatt maradnak. A verziók rögzítése
nem helyettesíti az M8-ban előírt hash-ellenőrzött offline wheelhouse-t és SBOM-ot.

Általános lockfile-ok: `src/engine/requirements-dev.lock` és
`src/engine/requirements-paddle.lock` (verziók, Python 3.13). Hash-ellenőrzött
offline wheelhouse és SBOM: M8 előtt kötelező.
