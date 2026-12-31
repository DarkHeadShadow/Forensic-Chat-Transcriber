# Változásnapló

A formátum a [Keep a Changelog](https://keepachangelog.com/hu/1.1.0/) ajánlását követi; verziózás: SemVer.

## [Nem kiadott]

## [0.1.0] – 2026-12-31

Az első végleges kiadás; a működés a 0.1.0-alpha.2-vel azonos.

### Hozzáadva

- Használati útmutató telepítéssel és felvételi tanácsokkal, magyarul (`docs/USER_GUIDE.md`) és angolul (`docs/USER_GUIDE.en.md`).

## [0.1.0-alpha.2] – 2026-12-31

### Javítva – téves szétválasztás (`RECON_VERSION = 6`)

- Tartalmi illesztés után a csonkán látott üzenet helye a teljes nézetből frissül; a később levágva látott darab nem kerül be másodszor.
- A felületpróba nem bukik el, ha egy rövid életű ablak a párbeszédablakok keresése közben eltűnik.

### Javítva – valós Signal-felvételen talált hibák

- Layout (Signal adapter 0.3.1; WhatsApp és Viber 0.1.1):
  - az Android navigációs sávja alatt a beviteli mező már nem számít üzenetnek (`system_bar_max_h_dp`);
  - a képernyő szélét érintő kis lebegő gomb nem buborék (`edge_overlay_max_dp`).
- Layout (Signal adapter 0.3.2):
  - a középen lebegő dátumcímke nem buborék;
  - a buborék nélküli nagy emojik sora egy üzenet, az igazítás szerinti iránnyal;
  - a szöveg nélküli, bizonytalan irányú törmelék nem teszi `unsupported`-tá a képkockát.
- Rekonstrukció (`RECON_VERSION = 5`):
  - a görgetés mértékét a képpontokból is méri (`reconstruction/scroll.py`); egyértelmű mérésnél az elemek a helyük alapján párosodnak, így egy kimaradó doboz nem töri szét a beszélgetést;
  - két szöveg nélküli buborék egyezése nem bizonyíték (valós felvételen hamis fotó-összevonást okozott).

### Hozzáadva – szabad kiadás előkészítése (2026-12-01)

- A telepítő figyelmeztet a hiányzó külső előfeltételekre (.NET 10 Desktop Runtime, Tesseract, ffprobe); nem blokkoló, csendes módban a naplóba kerül. README: Előfeltételek szakasz.

- Az Inno Setup telepítő lefordítva (`installer/FCT.iss`); a PyAV nélküli alpha csomag újraépítve. A telepítő a fejlesztői gépen kipróbálva (telepítés, letöltés SHA-256-tal, rossz lenyomat elutasítása, teljes eltávolítás); Windows Sandboxban (tiszta Windows 11) is kipróbálva hálózat nélkül és hálózattal: a GUI elindul, a teljes önellenőrzés sikeres; a .NET Desktop Runtime és a Tesseract külső előfeltétel. Jogtulajdonos: DarkHeadShadow (NOTICE).

- `LICENSE` (Apache-2.0) és `NOTICE`; ADR 0005: a PyAV és az FFmpeg nem része a csomagnak, külön, opcionálisan a telepítő által ellenőrzötten telepíthető (`components.json`, docs/COMPONENTS.md; a lenyomatok még üresek).
- A motor PyAV nélkül is betölt; a videófeldolgozás `pyav_missing` hibát ad. A csomagépítő alapból kihagyja a PyAV-ot; az alpha önellenőrzés ilyenkor „részleges” összegzést ad.

### Hozzáadva – M10: opcionális AI OCR (2026-12-01)

- MiniCPM-OCR adapter a helyi Ollamán (`fct_engine/ai/`):
  - csak loopback végpont, proxy és átirányítás tiltva, méret- és időkorlát;
  - modell-letöltés nincs;
  - determinisztikus mintavétel, rögzített és verziózott prompt (ADR 0004).
- AI-javaslatok elkülönítve (`0007_ai_suggestions.sql`, append-only):
  - javaslatonként forrás, bemeneti lenyomat, modell-lenyomat, prompt-lenyomat, paraméterek és gyanújelzések;
  - átvétel csak vizsgálói döntéssel, indokkal: review „update”, egy tranzakcióban a döntéssel.
- Gyanújelzések a hallucináció mintáira: ismétlés, prompt-visszhang, üres OCR melletti szöveg, túl hosszú kimenet, csonkolás.
- CLI `ai status|suggest|list|accept|reject`; IPC `ai_*` parancsok; GUI: AI menü (alapból kikapcsolt) és „AI-javaslatok” panel.
- Befagyasztott baseline (`benchmark/baseline/m9-baseline.json`) és AI-mérés (`benchmark/run_ai_benchmark.py`).
- Eredmény a vak e2e készleten (393 üzenet): AI CER 2,47%, baseline 0,11%; az AI 0 üzenetnél jobb, 177-nél rosszabb (ő/ű ékezetvesztés). Üres kivágásra mind a 12 esetben kitalált szöveget adott, ezt a jelzések mind jelölték. Az AI alapból kikapcsolt (docs/AI.md).

### Módosítva – M10

- `review_update` lényegi része tranzakción belül is hívható (`update_in_transaction`); a viselkedés változatlan.
- ADR 0003 kiegészítve: a helyi AI-futtató loopback elérése az egyetlen engedélyezett hálózati import (ADR 0004). A hagyományos lánc az AI-modult nem tölti be (teszt).

### Javítva – M9 harmadik kör (2026-12-01)

- Layout:
  - a dátumbuborék OCR-doboza a buborék belső része;
  - dátumbuborék csak legalább 0,6 kitöltési arányú felület lehet;
  - a világos idézetdoboz lyukait a tapétaszűrés előtti maszkon keressük (`_add_enclosed_holes`);
  - a levágott utolsó sor se címke, se törzs.
- Rekonstrukció: az eltérő dátum gyenge illesztési jel (0,1), nem tiltás.
- Benchmark: független `e2e-whatsapp-v3` és `e2e-viber-v3` készlet.
- Eredmény (v3): Viber 98,0%, WhatsApp 96,3% recall, 0 téves összevonás. A maradék hiba szegmenstörés. A Signal-regresszió változatlan.

### Javítva – M9 második kör (2026-12-01)

- Rekonstrukció: illesztéshez tartalmi bizonyíték kell; az elveszett vezető számjegyű idő nem ellentmondás; ékezet nélküli szövegösszevetés; az üzenet ideje a nézetek többségi ideje. `RECON_VERSION = 4`.
- Layout:
  - a Viber külső idejének keresése robusztusabb;
  - WhatsApp/Viber feladócímke csak színes sor lehet;
  - a levágott élig érő egyetlen sor se címke, se törzs.
- Benchmark: `--dataset-version`, független `e2e-whatsapp-v2` és `e2e-viber-v2` készlet.
- Eredmény: 0 téves összevonás. A v2 vak recall WhatsAppnál 96,5%, Vibernél 93,2%, ez a 98%-os célt nem éri el. A Signal-regresszió változatlan.

### Hozzáadva – M9 (2026-11-30)

- `whatsapp-android` és `viber-android` profil és layout-adapter (`profiles/whatsapp/`, `profiles/viber/`, `layout/whatsapp_android.py`, `layout/viber_android.py`).
- Szintetikus WhatsApp- és Viber-szerű képernyő-generátor (`tests/synthetic_messengers.py`), adapterenkénti layout-fixture-mátrix, integrációs teszt (`tests/integration/test_m9_messengers.py`).
- E2E benchmark messengerenként (`--messenger whatsapp|viber`): `e2e-whatsapp-v1`, `e2e-viber-v1`. A jelentések a `benchmark/reports/` mappában.
- Kiválasztás: háttérkisimítás a mozgásbecslésben statikus tapétához (`motion_flatten_delta`).
- Rekonstrukció: hónapnévvel írt teljes dátum (HU/EN); kettőspont nélkül olvasott idő; a hiányzó idő pótlása az entitás másik nézetéből.
- OCR: a törzsbe eső lábléc letakarása (`masked_regions`).
- GUI/CLI: az új profilok választhatók.

### Módosítva – M9

- A Signal-adapter konfigurációja M9-kapcsolókkal bővült; alapértékben mind kikapcsolt, a Signal-regresszió (`e2e-v1`) változatlan eredményt ad.
- `OCR_PIPELINE_VERSION = 3`, `RECON_VERSION = 3`: a korábbi OCR- és rekonstrukciós feladatok új futáskor nem hasznosulnak újra.
- A lábléc OCR-je piktogram-maszkolás nélkül fut.

### Ismert hibák – M9

- A vak benchmark-részhalmazon a WhatsApp recall 91,4%, a Viber recall 87,5%, és a WhatsAppnál 3 téves összevonás van. A cél >98%, illetve <0,1%. Részletek és okok: docs/BENCHMARK.md 7. szakasz.

### Hozzáadva – M8 (2026-11-30)

- E2E benchmark (`benchmark/run_e2e_benchmark.py`):
  - 30 videós, vak részhalmazzal ellátott `e2e-v1` készlet;
  - forrásalapú párosítás, Wilson-intervallum;
  - jelentés, manifest és ground truth.
- Release gate (`scripts/release_gate.py`), SBOM és licencjegyzék (`scripts/generate_sbom.py`, `docs/THIRD_PARTY.md`, `docs/sbom/`).
- Alpha csomag (`scripts/build_alpha.py`, `scripts/check_alpha.py`): helyben, hálózat és publikálás nélkül.
- Offline teszt (`tests/integration/test_m8_offline.py`); ékezetes útvonal teszt (`test_m8_unicode_paths.py`).
- `docs/BENCHMARK.md`, `docs/RELEASE.md`, `docs/USER_GUIDE.md`, `docs/release/`.
- GUI smoke: export a Mentés párbeszédablakon át és manifest-ellenőrzés.

### Javítva – M8

- **Layout (`signal-android` 0.3.0):** a dátumelválasztó szavai összevonódnak; a minimális szélesség és a nézetablak-szél kizárása hamis dátumot szűr.
- **Rekonstrukció (`RECON_VERSION` 2):**
  - összevetés az entitás minden nézetével;
  - fordított tartalmazás;
  - a dátum nem vesz részt a láthatósági próbában;
  - az időminta pipával is működik;
  - csonka lábléc ideje nem használt.
- **Tárolás:** atomikus átnevezés korlátos újrapróbálással (Windows-zárolás).
- **OCR és doctor:** a Tesseract nyelvi adatmappája munkakönyvtárként adódik át (ékezetes útvonal).
- **Desktop:**
  - nincs több `*_wpftmp.csproj` (VS Code C# Dev Kit);
  - teljes pack URI-k;
  - a Névjegy a kiadási verziót mutatja;
  - időzítésfüggetlen DPI- és smoke teszt.

### Módosítva – M8

- Verzió: fct_engine `0.1.0a1`, FCT.exe `0.1.0-alpha.1`.

### Hozzáadva – M7 (2026-11-30)

- IPC worker: `fct_engine/ipc/protocol.py` (boríték, verzió), `fct_engine/ipc/worker.py` (parancsok, háttérfeladat progress-szel és megszakítással, heartbeat); CLI `worker`; közös feldolgozási lánc: `fct_engine/process.py`.
- C# megoldás (`src/desktop/FCT.sln`, NuGet nélkül):
  - `FCT.Core`: IPC kliens, modellek, nézetmodellek;
  - `FCT.UI`: `FCT.exe` WPF – képkocka a forrás-befoglalóval, videó, review szerkesztő, szerkezeti javítás, kötegelt jóváhagyás előnézettel, HU/EN, sötét/világos téma, arculat B1–B6;
  - `FCT.Tests`: saját futtató; IPC, valódi worker, nézetmodellek, erőforrások, kontraszt, DPI, UI Automation smoke.
- `tests/unit/test_ipc_worker.py`, `tests/desktop_fixture.py`; `docs/DESKTOP.md`; `contracts/ipc.schema.json` 1-es verzió.

### Módosítva – M7

- `cli/commands.py`: a `process` a közös `run_process`-t hívja. Az `export/snapshot.py` és a worker a `review/working_set.job_inputs` függvényt használja.
- `scripts/test.ps1`: a .NET fordítás figyelmeztetés-mentes; a desktop tesztek a saját futtatóval futnak; a telemetria ki van kapcsolva.
- `.gitignore`: csak a gyökér `/models/` mappa kizárt.

### Hozzáadva – M6 (2026-11-30)

- Review műveleti API (`review/service.py`): `update`, `approve`, `add`, `merge`, `split`, `reorder`, `exclude`, `revert`, `history`, `list`; optimistic concurrency, egytranzakciós állapot + esemény + FTS + audit.
- Munkaváltozat és javítás-átvitel új rekonstrukcióba (`review/working_set.py`, `review/carryover.py`); keresés (`review/search.py`).
- Export (`export/snapshot.py`, `writers.py`, `branding.py`, `service.py`): JSON/CSV/TXT/HTML, négy változat, review-előzmény, SHA-256 manifest, `exports` napló, `verify-export`.
- HTML riport: a jóváhagyott logó hash-ellenőrzés után beágyazva (arculati B7).
- `0006_review.sql`; `contracts/export.schema.json` 1-es verzió, `contracts/export-manifest.schema.json`.
- CLI: `review …`, `search`, `export`, `verify-export`; a `process` kimenete az átvitelt is összesíti.
- `docs/REVIEW.md`, `docs/EXPORT.md`.
- Tesztek: 23 új, összesen 271: 270 sikeres, 1 indokoltan kihagyva.

### Módosítva – M6

- `reconstruction/pipeline.py`: új rekonstrukció a korábbi kézi döntéseket átvéve, ugyanabban a tranzakcióban lesz munkaváltozat; az eredeti sorrend rögzül; `fct.process_reconstruct/2` (`carry_over`, `active`).

### Hozzáadva – M5 (2026-11-30)

- Rekonstrukció: `reconstruction/align.py` (eltolás-keresés tartalmi összeférhetőséggel, Δy-konzisztenciával és láthatósági próbával; kétértelműség → review; részleges üzenetek átfedés szerinti egyesítése), `reconstruction/pipeline.py` (feladat, szegmensek, üzenetek, források, időbélyeg, FTS).
- `0005_reconstruction.sql`: `conversations.job_id`, `messages.job_id`, `messages.reconstruction_flags_json`, `region_ocr` (append-only).
- OCR: a dátumelválasztók felismerése (`region_ocr`); `OCR_PIPELINE_VERSION = 2`.
- CLI `process`: rekonstrukciós lépés és összesítés.
- `docs/RECONSTRUCTION.md` (példák, határesetek).
- Tesztek: 21 új, összesen 248; ebből 247 sikeres, 1 indokoltan kihagyva. Az M5 egységtesztjei: 12; az M5 teljes láncú integrációs tesztje: 1; a keskeny buborék láblécére: 8.

### Javítva – M5

- Layout (`signal-android` 0.2.0): keskeny buborék (például „OK”) láblécét a törzsszövegbe olvasztotta. Új paraméter: `footer_small_frac`.

### Hozzáadva – M4 (2026-11-29)

- OCR: `ocr/engine.py` (semleges interfész), `ocr/tesseract.py` (Tesseract CLI, stdin/TSV, modell-lenyomat és -rögzítés, csendes nyelvkiesés felismerése), `ocr/preprocess.py` (polaritás-normalizálás, kontrasztnyújtás, változatok, piktogram-maszkolás), `ocr/metrics.py` (CER/WER, NFC, hibakategóriák), `ocr/config.py`, `ocr/pipeline.py` (OCR-feladat, minden kísérlet megőrzése, review-jelzések).
- `0004_ocr_attempts.sql`; profilok `ocr` szakasza (rögzített modell-lenyomatokkal); CLI `process`: OCR-lépés, `--lang`, `--ocr-engine`.
- Benchmark: `benchmark/run_ocr_benchmark.py`, jelentés `benchmark/reports/ocr-2026-11-29.{md,json}` (1800 minta, 5 változat).
- Szintetikus OCR-minták (`tests/synthetic_text.py`); a Signal-generátor TrueType (magyar ékezetes) szöveget, sortördelést és szöveges ground truth-ot kapott.
- `docs/OCR.md`. Fejlesztői függőség: Pillow 13.0.0.
- Tesztek: 26 új (összesen 220: 219 sikeres, 1 indokoltan kihagyva).

### Módosítva – M4

- `video/frame_store.py`: `read_verified_png` (a layout és az OCR közösen használja).

### Hozzáadva – M3 (2026-11-29)

- Layout-felismerés: `layout/model.py` (adatmodell, adapter-szerződés), `layout/signal_android.py` (Signal Android, világos/sötét), `layout/generic.py` (generikus mód), `layout/evaluate.py` (mérés annotált mintán), `layout/pipeline.py` (layout-feladat).
- `profile.py`: profilbetöltés (kiválasztás + layout-adapter); `profiles/signal/profile.json` + leírás; a generikus profil `layout_adapter` kulcsot kapott.
- `jobs.py`: közös feladat-életciklus (idempotencia, `--resume`, megszakítás, takarítás).
- `0003_layout.sql`: `frame_layouts`, `layout_regions`, `observations.job_id`; append-only triggerek.
- Kiválasztás-ROI (`roi_top_frac`, `roi_bottom_frac`).
- CLI `process`: a képkocka-lépés után layout-lépés; a `verify` a buborék-kivágásokat is ellenőrzi.
- `docs/LAYOUT.md`; szintetikus Signal-szerű generátor és idegen felületek (`tests/synthetic_signal.py`).
- Tesztek: 34 új (összesen 194: 193 sikeres, 1 indokoltan kihagyva).

### Módosítva – M3

- `video/pipeline.py`: a közös `jobs` életciklusra épül (viselkedés változatlan, az M2 tesztek változatlanul sikeresek).
- `selection/config.py`: a profilbetöltés a `profile` modulra delegál.

### Hozzáadva – M2 (2026-11-29)

- Képkocka-pipeline: `video/decoder.py` (PyAV, fájlobjektumos megnyitás, PTS/time_base, forgatás, VFR), `video/continuity.py` (decode_error, corrupt_frame, timestamp_jump, stream_ended_early), `video/frame_store.py` (veszteségmentes PNG + SHA-256, bbox-ellenőrzött crop), `video/pipeline.py` (feladat, idempotencia, `--resume`, megszakítás, záró hash-ellenőrzés, atomikus véglegesítés).
- Kiválasztás: `selection/config.py` (profilból betölthető, szigorúan ellenőrzött küszöbök, konfiguráció-hash), `selection/metrics.py` (élesség, globális és helyi különbség, fázis-korrelációs átfedés, hisztogram), `selection/selector.py` (állapotgép, gapek).
- `profiles/generic/profile.json` + leírás; `docs/FRAME_SELECTION.md`.
- `0002_gap_job_link.sql`: gap ↔ feladat kapcsolat.
- CLI: `process`; a `verify` a képkocka-PNG-ket is ellenőrzi.
- Futásidejű függőségek: PyAV, NumPy, OpenCV-headless (lockfile frissítve).
- Tesztek: 65 új (összesen 160: 159 sikeres, 1 indokoltan kihagyva), köztük valódi x264 integráció és memóriamérés.

### Módosítva – M2

- `test_storage.py`: a módosított migráció tesztje több migrációval is helyes.

### Hozzáadva – M1 (2026-11-29)

- Ügyadatbázis: `storage/sql/0001_initial.sql` (16 tábla, FTS5 ékezethű/ékezetfüggetlen index, append-only és változtathatatlansági triggerek); migrációs motor ellenőrzőösszeggel (`storage/migrations.py`); kapcsolatkezelés WAL/hálózati meghajtó felismeréssel (`storage/db.py`).
- Hash-láncolt audit napló és láncellenőrzés (`storage/audit.py`).
- Ügymappa létrehozás/megnyitás (`storage/case.py`), atomikus `case.json`.
- Bizonyítékkezelés: streaming SHA-256/SHA-512 (`evidence/hashing.py`), ffprobe metaadat biztonságos hívással (`evidence/probe.py`), read-only ingest (`evidence/ingest.py`), integritás-ellenőrzés (`evidence/verify.py`).
- CLI: `case init`, `ingest`, `verify` (`--json`, `--examiner`, `--sha512`, `--check-source`); strukturált hibák (`errors.py`) egységes kilépési kódokkal.
- Közös külsőprogram-kereső (`external_tools.py`); a `doctor` támogatja az `FCT_TESSDATA` mappát.
- Tesztek: 72 új teszt (hash, tárolás, audit, ügy, ingest, verify, valódi ffmpeg/ffprobe integráció) – összesen 95, ebből 94 sikeres, 1 indokoltan kihagyva.
- `.gitattributes`, `src/engine/requirements-dev.lock`.

### Módosítva – M1

- `scripts/test.ps1`: .venv nélkül 4-es kóddal leáll (a részleges unittest-tartalék megszűnt, mert az M1 tesztek pytestet igényelnek); a kihagyott tesztek okát kiírja.
- VS Code taskok és indítási konfiguráció: `FCT_TESSDATA` beállítása.

### Javítva – M1

- `pyproject.toml`: a csomagleírás a csomaggyökéren belüli `src/engine/README.md`-re hivatkozik (a korábbi `../../README.md` miatt a szerkeszthető telepítés meghiúsult).

### Hozzáadva – M0 (2026-11-29)

- Projektváz a plan.md 4. szakasza szerint.
- `fct_engine` 0.0.1: `python -m fct_engine doctor [--json]`; egységes kilépési kódok.
- Konfiguráció: `ruff.toml`, `mypy.ini`, `pytest.ini`, `.editorconfig`, `.gitignore`, VS Code `settings`/`tasks`/`launch`.
- Szkriptek: `bootstrap.ps1`, `test.ps1`, `verify-offline.ps1` (M8 helyfoglaló).
- Dokumentáció: README, STATUS, ARCHITECTURE, FORENSIC_POLICY, SECURITY, NAMING, DEPENDENCIES, BRANDING; ADR 0001–0003.
- IPC boríték sématervezet, export séma helyfoglaló.
- Jóváhagyott FCT arculati csomag változatlanul az `assets/` mappában, SHA-256 jegyzékkel.
