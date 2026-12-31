# FCT – Forensic Chat Transcriber

![FCT logó](assets/logos/FCT-logo-600.png)

Offline eszköz képernyőfelvételek és lefényképezett kijelzők videóiból látható chat üzenetek forráshoz visszavezethető rekonstrukciójára (szöveg, irány, dátum/idő, sorrend, csatolmányok, reakciók). **Nem** eredeti messenger adatbázis visszaállítása, és nem pótol hiányzó tartalmat.

> **Állapot:** alpha (0.1.0-alpha.2), M0–M10 kész: parancssor, Windows grafikus felület (`FCT.exe`) és telepítő-forrás. A pontosság csak szintetikus adaton mért. Valódi Signal-felvételen eddig egy rövid részleten volt hibakeresés, referencia-átirat nélkül, ezért **a program éles ügyadat feldolgozására nem alkalmas** (lásd [STATUS.md](STATUS.md) és [docs/RELEASE.md](docs/RELEASE.md)). Az alpha binárisok a Releases oldalon vannak; a csomag egésze GPL-3.0 szerint terjeszthető ([licenses/](licenses/)), a saját forráskód Apache-2.0.

## Előfeltételek (telepített programhoz)

Az FCT Apache-2.0 licencű ([LICENSE](LICENSE)). A kiadott csomag tartalmazza a PyAV-ot (videódekódolás). A telepítő a következőket **nem** tartalmazza; hiányukra figyelmeztet:

| Előfeltétel | Mire kell | Honnan |
| --- | --- | --- |
| .NET 10 Desktop Runtime | a grafikus felület (`FCT.exe`) indulásához | https://dotnet.microsoft.com/download/dotnet/10.0 |
| Tesseract OCR magyar és angol nyelvi adatokkal | szövegfelismerés | https://github.com/UB-Mannheim/tesseract/wiki |
| ffmpeg/ffprobe | videófeldolgozás | a telepítő kérésre letölti, SHA-256 ellenőrzéssel ([docs/COMPONENTS.md](docs/COMPONENTS.md)) |

## Dokumentáció

- [plan.md](plan.md) – fejlesztési terv és kötelező követelmények
- [FCT-arculati-integracio.md](FCT-arculati-integracio.md) – arculati követelmények; állapot: [docs/BRANDING.md](docs/BRANDING.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/FORENSIC_POLICY.md](docs/FORENSIC_POLICY.md), [docs/SECURITY.md](docs/SECURITY.md), [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md), [docs/NAMING.md](docs/NAMING.md)
- Képkocka-kiválasztás: [docs/FRAME_SELECTION.md](docs/FRAME_SELECTION.md)
- Layout-felismerés: [docs/LAYOUT.md](docs/LAYOUT.md)
- OCR: [docs/OCR.md](docs/OCR.md), benchmark: [benchmark/reports/](benchmark/reports/)
- Rekonstrukció: [docs/RECONSTRUCTION.md](docs/RECONSTRUCTION.md)
- Kézi javítás és keresés: [docs/REVIEW.md](docs/REVIEW.md); export és manifest: [docs/EXPORT.md](docs/EXPORT.md)
- Grafikus felület és IPC: [docs/DESKTOP.md](docs/DESKTOP.md)
- Használati útmutató: [magyar](docs/USER_GUIDE.md), [English](docs/USER_GUIDE.en.md); kiadás (alpha): [docs/RELEASE.md](docs/RELEASE.md)
- Benchmark-módszertan: [docs/BENCHMARK.md](docs/BENCHMARK.md); licencek és SBOM: [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md)
- Döntések: [docs/adr/](docs/adr/)

## Gyors kezdés

Fejlesztői környezet (egyszer; hálózatot igényel):

```powershell
.\scripts\bootstrap.ps1 -PythonVersion 3.13 -AllowNetwork
```

Használat a repository gyökeréből (PowerShell):

```powershell
$py = ".\.venv\Scripts\python.exe"
$env:FCT_TESSDATA = "$PWD\models\tessdata"     # eng + hun + osd nyelvi adatok
& $py -m fct_engine doctor                     # környezetfelmérés (0 = rendben, 5 = hiányzó komponens)
& $py -m fct_engine case init --case-dir D:\FCT-Cases\Demo --name "Demó"
& $py -m fct_engine ingest --case-dir D:\FCT-Cases\Demo --input .\felvetel.mp4 --sha512
& $py -m fct_engine process --case-dir D:\FCT-Cases\Demo --evidence-id <UUID> --profile signal-android
& $py -m fct_engine review list --case-dir D:\FCT-Cases\Demo --status needs_review
& $py -m fct_engine review update --case-dir D:\FCT-Cases\Demo --message-id <M> --field text --value "…" --expected-revision 1 --reason "…"
& $py -m fct_engine review approve --case-dir D:\FCT-Cases\Demo --message-id <M> --expected-revision 2
& $py -m fct_engine search --case-dir D:\FCT-Cases\Demo --query talalkozunk --folded
& $py -m fct_engine export --case-dir D:\FCT-Cases\Demo --format html --output D:\FCT-Cases\Demo\exports\demo.html
& $py -m fct_engine verify-export --manifest D:\FCT-Cases\Demo\exports\demo.html.manifest.json --case-dir D:\FCT-Cases\Demo
& $py -m fct_engine verify --case-dir D:\FCT-Cases\Demo --check-source
```

Minden parancs elfogad `--json` (gépi kimenet) és `--examiner <azonosító>` (audit) kapcsolót. Kilépési kódok: 0 siker, 2 hibás paraméter, 3 bemeneti/integritási hiba, 4 feldolgozási hiba, 5 részleges eredmény, 130 megszakítás.

Grafikus felület (fejlesztői elrendezésben):

```powershell
$env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"
dotnet build src\desktop\FCT.sln
.\src\desktop\FCT.UI\bin\Debug\net10.0-windows\FCT.exe --case D:\FCT-Cases\Demo
```

Teljes minőségkapu (pytest, ruff, mypy, .NET fordítás és desktop tesztek; a kihagyott lépéseket külön kiírja): `.\scripts\test.ps1`

Külső programok helye környezeti változóval is megadható: `FCT_FFMPEG`, `FCT_FFPROBE`, `FCT_TESSERACT`, valamint a nyelvi adatoké: `FCT_TESSDATA`.

A PaddleOCR kizárólag összehasonlító motor; külön `.venv-paddle` és helyi
modellek szükségesek (`FCT_PADDLE_PYTHON`, `FCT_PADDLE_MODELS`). Részletek:
[docs/OCR.md](docs/OCR.md) és [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md).

## Szerkezet

```text
assets/            jóváhagyott arculati csomag (változatlan eredeti, SHA256SUMS)
contracts/         IPC és export JSON sémák
docs/              architektúra, irányelvek, ADR-ek
src/engine/        Python feldolgozómotor (fct_engine)
src/desktop/       C# WPF felület (M7)
profiles/          messenger layout profilok (Signal: M3, WhatsApp és Viber: M9)
tests/             unit / integration / e2e tesztek, szintetikus fixture-ök
benchmark/         mérési manifest, ground truth, jelentések (M8)
scripts/           bootstrap, test, verify-offline
installer/         Inno Setup telepítő (FCT.iss)
```

## Alapszabályok

Futásidőben nincs hálózati forgalom. Valódi ügyadat, videó, adatbázis, export soha nem kerül a repositoryba. Minden saját forrásfájl magyar nyelvű fejléccel és dokumentációval készül (plan.md 13. szakasz).
