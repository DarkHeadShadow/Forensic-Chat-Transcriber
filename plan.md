# FCT – Forensic Chat Transcriber

**Fejlesztési terv és végrehajtási utasítás VS Code coding agent számára**  
Verzió: 1.1 | 2026-11-27 | Célkiadás: v0.1.0-alpha | Nyelv: HU/EN

## 0. Név és projektazonosítók

Munkanév: Forensic Chat Transcriber (FCT). Repository: `Forensic-Chat-Transcriber`; executable: `FCT.exe`; Python package: `fct_engine`; C# namespace: `FCT`. A nyilvános webes pontosnév-keresés nem adott azonos nevű terméket, de a közvetlen GitHub keresés nem volt elérhető, és a védjegy-adatbázisokban nem történt sikeres konkrét névlekérdezés. A név ideiglenes, nem jogilag tisztázott. Kiadás előtt ellenőrizd a GitHub repository keresőt, EUIPO TMview, WIPO Global Brand Database és SZTNH e-kutatás felületeit; pontos és hasonló megjelöléseket, különösen a 9. és 42. nizzai osztályban. A név leíró jellege korlátozhatja a védjegyoltalmat. Dokumentáld a lekérdezéseket és dátumot a `docs/NAMING.md` fájlban. Ne publikálj vagy regisztrálj automatikusan.

## 1. Kötelező agent utasítások

- A megnyitott workspace gyökerében dolgozz; ajánlott Windows elérési út `E:\Projectek\Forensic-Chat-Transcriber`, de ne hozz létre másutt projektet jóváhagyás nélkül. Elsőként vizsgáld meg a létező fájlokat és `git status` állapotot. Ne írj felül felhasználói módosításokat.
- Első körben csak M0, majd jelentés és jóváhagyás. Minden további mérföldkő külön, tesztekkel és ellenőrizhető eredményekkel. Ne jelents késznek nem futtatott vagy sikertelen tesztet.
- Ne telepíts globálisan, ne módosíts execution policy-t, ne futtass adminisztrátori parancsot, ne tölts le modellt, ne pusholj, ne publikálj, ne törölj adatot engedély nélkül. Hálózatot csak jóváhagyott fejlesztési függőségekhez használj; futásidőben nincs külső adatforgalom.
- Kód és API azonosítók angolul; felhasználói felület HU/EN; dokumentáció magyarul, UTF-8. Használj típusannotációt, strukturált hibákat, kis modulokat, dependency injectiont. Ne rejts el hibákat általános except blokkal.
- Minden szakasz végén: módosított fájlok, parancsok, tesztszámok, hibák, kockázatok, következő lépés. Frissítsd `STATUS.md`, `CHANGELOG.md` és a checklistet. Git commit csak jóváhagyással; valódi ügyadat soha nem kerülhet Gitbe.

## 2. Cél és hatókör

Képernyőfelvételek és lefényképezett kijelzők videóinak feldolgozása: látható chat üzenetek szövege, feladóirány, dátum, idő, sorrend, látható csatolmányok és reakciók, mind visszavezethetően a forrásképkockára. Nem eredeti messenger adatbázis visszaállítása. Nem készítünk hiányzó szöveget, nem azonosítunk személyt pusztán buborékpozícióból. Hangátírás külön opcionális későbbi modul.

MVP: Signal Android, HU/EN, világos/sötét téma, álló videó; MP4/MOV/MKV és PNG/JPG; CLI, majd Windows GUI, manuális javítás, SQLite/FTS5, JSON/CSV/TXT/HTML export. Viber és WhatsApp következő kiadás; Messenger, Telegram, SMS, Instagram, Discord, Threema, Teams és generikus adapter később. iOS, desktop és kamerás perspektíva-korrekció külön validációs profil; MVP nem garantálja.

## 3. Architektúra és technológia

- C# WPF, .NET 10 LTS jelölt: Windows UI, ügykezelés, feladatvezérlés, keresés és review. Python 3.12 jelölt: feldolgozómotor. SQL: SQLite FTS5. FFmpeg/ffprobe és PyAV: időbélyeghelyes dekódolás; OpenCV/NumPy/Pillow: képelemzés. Tesseract hun+eng és PaddleOCR jelöltek; MiniCPM-OCR-HUN adapter kizárólag későbbi, külön jóváhagyott AI szakaszban. M0-ban ellenőrizd a ténylegesen elérhető kompatibilis verziókat, licenceket, csomagokat; rögzítsd lockfile-ban. Ne válassz automatikusan GPU-only csomagot.
- C# indítja a Python workert subprocessként, shell nélkül; UTF-8 JSON Lines stdin/stdout, stderr diagnosztika. Minden üzenet: `schema_version`, `request_id`, `job_id`, `type`, `payload`. Típusok: `start`, `cancel`, `progress`, `result`, `error`, `heartbeat`. Ne legyen chat szöveg a diagnosztikai logban. Verzióütközésnél állj le. FastAPI csak későbbi szerverüzemmódhoz, MVP-ben nincs hallgatózó port.
- A Python worker legyen az ügyadatbázis egyetlen írója; C# olvasás read-only kapcsolattal és review parancsokkal a worker felé. Tranzakciók, foreign_keys ON, WAL helyi lemezen; ne használj hálózati megosztáson aktív WAL adatbázist. Export konzisztens snapshotból. C++/Rust csak mért szűk keresztmetszet esetén; TypeScript webes felület később.
- Célgép: Windows 11, i7-8700, 48 GB RAM, RX580 8 GB. CPU alapértelmezett; 2 OCR worker és korlátozott queue (32 elem) induló konfiguráció, mérés után hangolható. GPU opt-in, CPU fallback, sem ROCm, sem CUDA támogatást ne feltételezz. DL380 későbbi kötegelt feldolgozásra, nem MVP követelmény.

## 4. Repository és workspace

```text
plan.md
README.md
STATUS.md
CHANGELOG.md
.gitignore
.editorconfig
.vscode/{settings.json,tasks.json,launch.json}
contracts/{ipc.schema.json,export.schema.json}
src/engine/pyproject.toml
src/engine/fct_engine/{cli,ipc,evidence,video,selection,layout,ocr,reconstruction,storage,export,review}/
src/desktop/FCT.sln
src/desktop/{FCT.UI,FCT.Core,FCT.Data,FCT.Tests}/
profiles/{signal,viber,whatsapp,generic}/
tests/{unit,integration,e2e,fixtures}/
benchmark/{manifest,ground_truth,reports}/
scripts/{bootstrap.ps1,test.ps1,verify-offline.ps1}
docs/{ARCHITECTURE,FORENSIC_POLICY,SECURITY,NAMING,DEPENDENCIES}.md
installer/
```

Az ügyadat külön felhasználó által kijelölt mappában: `case.json`, `evidence/`, `derived/frames/`, `derived/crops/`, `db/case.sqlite`, `audit/`, `exports/`, `tmp/`. `.gitignore`: `.venv`, build, modellek, ügyek, videók, adatbázisok, exportok, logok, kivéve kifejezetten engedélyezett szintetikus fixture. Tesztadat kizárólag mesterséges vagy jogszerűen anonimizált.

## 5. Bizonyítéki és adatmodell szerződés

- Forrás read-only; streaming SHA-256 és opcionális SHA-512, méret és eredeti fájlnév, ffprobe JSON, import UTC, feldolgozó verzió. Másolat esetén hash egyezés, atomikus véglegesítés. Ellenőrizd az eredeti hash-t a feldolgozás végén; eltérés esetén INVALID és export tiltás. Az eredeti hitelességét a hash önmagában nem igazolja.
- Táblák: `cases`, `evidence`, `jobs`, `frames`, `conversations`, `participants`, `observations`, `ocr_attempts`, `messages`, `message_sources`, `review_events`, `gaps`, `attachments`, `audit_events`, `exports`, `schema_migrations`. UUID azonosítók, FK, index evidence_id és időpozíció szerint. FTS5 index a jóváhagyott vagy ennek hiányában OCR szövegre, eredetjelöléssel; magyar ékezetes és ékezetfüggetlen keresés külön tesztelendő. Audit és OCR nyers adatok append-only alkalmazásszinten.
- Frame: evidence_id, stream_index, decode_index, PTS egész, time_base számláló/nevező, video_position_us, width, height, sha256 (mentett PNG), kiválasztási ok, élességi pontszám. Hiányzó PTS külön állapot; ne számolj sorszám/FPS alapján hamis pontossággal. VFR és elforgatási metaadat kezelése. Bounding box eredeti, orientált frame pixelkoordinátában, `[x,y,width,height]`; transzformáció dokumentált.
- Observation: frame_id, bbox, crop_hash, layout_profile/version, direction incoming/outgoing/unknown, sender_label_raw nullable, text_raw, displayed_time_raw, date_raw, partial flags, OCR attempt IDs. Message: conversation_id, order_index, direction, participant nullable, text_candidate, text_verified nullable, review_status, timestamp_raw, timestamp_normalized nullable, timestamp_status observed/inferred/unknown, provenance. Időzóna ismeretlen marad, ha nem látható. Videóidő külön mező. Egy message több observationhoz kapcsolódhat. Gap rekord: ok, videóintervallum, bizonytalanság.
- Audit esemény: UTC, actor, action, object_id, canonical JSON, previous_hash, event_hash. Hash-lánc manipulációjelző, nem változtathatatlansági garancia; külső checkpoint opcionális. Naplózz importot, konfigurációt, modellhash-t, döntéseket, javításokat, exportot. Normál log ne tartalmazzon chat tartalmat; ügyadatot ACL védi.
- Review művelet: eredeti és új érték, indok, vizsgáló, UTC, forrás, revízió. Visszavonás új eseményként. Sem OCR, sem LLM nem írhatja felül nyers megfigyelést. Export minden rekordnál review státuszt és forráshivatkozást adjon.

## 6. Feldolgozási algoritmus

1. ffprobe validáció, stream kiválasztása, forgatás, változó FPS kezelése. A dekódolás hibáinál jelölj hiányt; ne hallgass el sérült szakaszt. A folyamat streamelve működjön, ne töltse RAM-ba a teljes videót.
2. Adaptív frame selection: minden dekódolt frame olcsó előszűrése kicsinyített ROI-n; mozgás/optical flow, SSIM vagy pHash, Laplacian élesség. Nyugalmi szakaszban induló OCR maximum 2 fps, görgetés közben jelölt sűrűbb kiválasztás akár minden frame-ig. Az intervallum új információja és átfedése elsőbbséget élvez; homályos/gyors szakasznál coverage gap. A küszöbök profilban konfigurálhatók és benchmarkkal kalibrálandók, nem végleges konstansok.
3. Layout adapter: fejléc, viewport, dátumelválasztó, bubble, timestamp, sender, reply quote, attachment, reaction régiók. Ne olvasd duplán az idézett üzenetet új üzenetként. Profilválasztás manuálisan felülírható; ismeretlen UI esetén generic mód és warning. Színek önmagukban nem elegendők. Kamerás videó korrekció csak opcionális, eredeti frame referencia kötelező.
4. OCR: eredeti crop változatlan; származtatott grayscale, kontraszt, nagyítás, küszöbölés külön. `OcrEngine` protokoll `recognize(image, languages, config) -> OcrResult`; eredmény text, boxes, confidence nullable, engine/model/version/hash, duration, preprocessing. Tesseract baseline; PaddleOCR második jelölt; MiniCPM nem használható az AI előtti szakaszban. Confidence motoronként eltérő, kalibrálatlan pontszámot ne hasonlíts közvetlenül. Eltérések review sorba; emoji nem felismerhető esetben jelölés, ne találj ki karaktert.
5. Rekonstrukció: egymás utáni viewportok illesztése görgetési irány, relatív pozíció, szomszédos buborékok, szöveg, idő és irány alapján. Szekvenciaillesztés (dinamikus programozás) több lehetséges egyezéssel; szövegazonosság önmagában soha nem deduplikál. Azonos „OK” üzenetek külön maradnak, ha külön buborék. Irányváltásnál korábbi megfigyelésekhez kapcsolás; vágás vagy chatváltás külön szegmens. Bizonytalan összevonás kézi review. Részleges üzenet csak egyértelmű átfedés esetén egyesíthető; minden rész forrása megmarad. Ellentmondásnál ne rendezz kényszerrel dátum szerint; jelöld bizonytalannak.
6. Tárolás tranzakcióban, checkpoint, idempotens újrafuttatás evidence+pipeline/config/model hash alapján. Megszakításkor CANCELLED, újraindítás explicit resume; ne duplikáld az üzeneteket. A staging fájlok és eredmények elkülönülnek.

## 7. CLI és GUI szerződés

A következő parancsokat implementáld fokozatosan (nem meglévő parancsok):

```powershell
python -m fct_engine doctor
python -m fct_engine case init --case-dir D:\FCT-Cases\Demo
python -m fct_engine ingest --case-dir D:\FCT-Cases\Demo --input .\tests\fixtures\signal-demo.mp4
python -m fct_engine process --case-dir D:\FCT-Cases\Demo --evidence-id <UUID> --profile signal-android --lang hun,eng --device cpu
python -m fct_engine verify --case-dir D:\FCT-Cases\Demo
python -m fct_engine export --case-dir D:\FCT-Cases\Demo --format json --output D:\FCT-Cases\Demo\exports\demo.json
```

Exit code: 0 siker, 2 hibás paraméter, 3 input/integritási hiba, 4 feldolgozóhiba, 5 részleges eredmény, 130 megszakítás. Gépi JSON output opció; progress stderr vagy IPC, nem keveredhet exporttal.

WPF MVVM: bal oldalt ügyek/fájlok, középen video és forráscrop overlay, jobb oldalt chat és review. Üzenetkattintás PTS szerinti seek, a pontos PNG megjelenítése mindig elérhető, ha a lejátszó seek közelítő. Szűrés review státusz, feladóirány, dátum, szöveg szerint; nyers és javított változat egymás mellett. Sötét/világos, HU alapértelmezett, EN választható. Feladatsor, progress, megszakítás, újranyitás, hibajelentés. UI szál nem blokkolható. Ismeretlen feladó és idő látható jelzést kap.

## 8. Export és biztonság

JSON verziózott schema, CSV UTF-8 (Excel kompatibilis BOM opcionális, formula injection elleni védelem külön dokumentált), TXT és statikus HTML escape-elve, külső JS/font/CDN nélkül. Forrás: evidence SHA-256, frame ID, PTS, bbox, relatív crop link, review státusz, pipeline verzió. Manifest SHA-256 az exportfájlokról, export UTC és beállítások; részleges export feltűnő jelölése. Később PDF/DOCX/XLSX és MAIL-Scope/Selector kompatibilis adapter, csak igazolt import szerződéssel. Az export nem automatikusan hiteles jegyzőkönyv.

Nincs telemetry, automatikus modelldownload, cloud OCR. FFmpeg subprocess argumentumlista, timeout, file-only input és hálózati protokoll tiltása; rosszindulatú vagy túl nagy médiára limit, hibás fájlnál kontrollált leállás. Útvonalbejárás, symlink/junction és export overwrite ellen védelem. Nincs adatfuttatás az OCR szövegéből. LLM később opcionális, a chat szöveg untrusted data; nincs eszközhívás, automatikus módosítás vagy külső hálózat. Függőségi licenc/SBOM, modellhash és offline csomag ellenőrzése kiadás előtt.

## 9. Mérföldkövek és elfogadási feltételek

- [ ] **M0 – Felmérés és scaffolding.** `git status`, `python --version`, `dotnet --info`, `ffmpeg -version`, `ffprobe -version`, `tesseract --version`, `tesseract --list-langs`. Hiány esetén dokumentáld, ne telepíts engedély nélkül. Hozd létre könyvtárakat, README, STATUS, ADR (IPC, storage, offline), minimális Python csomag és smoke teszt, VS Code taskok. Elfogadás: ellenőrzött környezetjelentés, smoke teszt futtatása vagy dokumentált blocker. STOP.
- [ ] **M1 – Evidence és storage.** Migrációk, streaming hash, metadata, read-only ingest, verify és audit. Teszt: ismert hash, sérült fájl, másolat, duplikált import, módosított input, unicode path. Elfogadás: eredeti hash változatlan, módosítást verify kimutatja.
- [ ] **M2 – Frame pipeline.** PTS, VFR, rotation, selection, crop és hash. Teszt: szintetikus CFR/VFR, gyors scroll, homály, vágás, sérült videó. Elfogadás: minden mentett frame visszakereshető, gaps jelöltek, RAM nem nő lineárisan a videó hosszával.
- [ ] **M3 – Signal layout.** Android light/dark profil, ROI, buborékok, részleges és quote felismerés. Teszt: több felbontás, betűméret, csoport, ismeretlen felület. Elfogadás: annotált fixture-ökön bbox/irány mérés, unsupported állapot nem hamis pozitív.
- [ ] **M4 – OCR.** Tesseract kötelező első baseline, PaddleOCR külön összehasonlító hagyományos OCR jelölt, opcionálisan Windows OCR. MiniCPM futtatása tilos az AI kapuig; csak semleges OCR interfész készül. A meglévő `E:\Projectek\MINICPM_OCR_HUN` projektet csak engedéllyel és read-only módon vizsgáld; ne módosítsd. Mock nem helyettesíti a valós OCR integrációs tesztet. Elfogadás: motorverziók és hash-ek, HU ékezetes minták, offline futás, hibás modell kezelés.
- [ ] **M5 – Rekonstrukció.** Sequence alignment, partial merge, irányváltás, gaps, ismétlődő üzenetek. Teszt: A B C / B C D, egymás utáni két azonos OK, visszagörgetés, dátumváltás, chatváltás. Elfogadás: arany mintán helyes sorrend, források, nincs hamis összevonás kritikus fixture-ökön.
- [ ] **M6 – CLI, keresés, export.** Case/ingest/process/verify/export, FTS5, schema, HTML/CSV biztonság. Elfogadás: végponttól végpontig szintetikus videó feldolgozása és manifest ellenőrzése.
- [ ] **M7 – C# GUI és IPC.** MVVM, subprocess, progress/cancel, videó, crop és review. Teszt: IPC verzióhiba, worker crash, megszakítás, HU/EN, review revízió. Elfogadás: valódi Windows smoke test, forrásra ugrás és újranyitás.
- [ ] **M8 – Benchmark és alpha csomag.** Független tesztkészlet, mérési jelentés, offline telepítés teszt VM-ben, függőséglicencek, dokumentáció. Inno Setup csak jóváhagyott csomagolásnál. Elfogadás: release gate teljesül vagy alpha korlátozások világosan jelöltek; nincs automatikus publikálás.
- [ ] **M9 – Viber/WhatsApp.** Adapterenként külön fixture és benchmark; Signal regresszió kötelező. Ezt követően Telegram/Messenger stb., PDF és további exportok. Az AI modulok csak M10-ben, külön jóváhagyással indulhatnak.

## 10. Benchmark és release gate

Kezdetben 30 szintetikus rövid videó, legalább 300 annotált üzenet; később 1000 annotált üzenet és több UI profil. Külön tuning és vak teszt, videónként szétválasztva; duplikált frame nem önálló tesztminta. Ground truth: üzenet szövege, sorrend, irány, látható idő, frame intervallum, bbox, olvashatóság. Két független ellenőrző az éles gold mintákhoz; single-reviewed külön kategória. Ne átlagold együtt a minőségi szinteket. Mérd CER/WER, message precision/recall, false merge/split, order accuracy, direction accuracy, timestamp accuracy, provenance coverage, idő és peak RAM. CER Unicode NFC, nyers és normalizált eredmény külön. A hiányzó és olvashatatlan eseteket külön jelentsd, ne rejtsd el a nevezőből.

Célértékek (nem mért eredmények): jó minőségű olvasható tesztanyag CER <2%, recall >98%, irány >99%, téves összevonás <0,1%, sorrend >99%, forráslefedettség 100%. Kis mintán a ritka hibaarány nem igazolható megbízhatóan; adj számlálót/nevezőt és konfidenciaintervallumot, ne állíts általános forenzikai validáltságot. Kötelező alpha gate: minden kritikus integritás, provenance, offline, XSS/CSV és ismétlődő üzenet teszt sikeres; egyéb célok elmaradását dokumentáld és korlátozd a támogatott profilt.

## 11. VS Code és tesztparancsok

A jóváhagyott környezet telepítése után a repo gyökeréből, PowerShellben (a `py` launcher hiányában használd a felmért Python 3.12 binárist):

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e 'src/engine[dev]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src/engine tests
.\.venv\Scripts\python.exe -m mypy src/engine/fct_engine
dotnet build src/desktop/FCT.sln
dotnet test src/desktop/FCT.sln --no-build
```

A pip telepítés hálózatot igényelhet: csak engedéllyel; offline csomaghoz lockolt wheelhouse és hash-ellenőrzés. .NET restore ugyanez. M0-ban csak a már létező célokat futtasd. VS Code taskok: FCT Doctor, Python Test, Python Lint, Desktop Build, Desktop Test, Run CLI, Run Desktop; launch konfiguráció CLI/debug és WPF. Az interpreter a workspace `.venv` legyen; ne kényszeríts PowerShell policy módosítást.

## 12. Első végrehajtási utasítás

Olvasd el ezt a fájlt teljes egészében. Kezdd kizárólag M0-val. Ellenőrizd a környezetet és a meglévő workspace-t, készíts rövid állapotjelentést, hozd létre a jóváhagyott projektvázat és minimális teszteket. A hiányzó függőségeket listázd, ne telepítsd automatikusan. Ne kezdj OCR/GUI implementációt, ne nyúlj más projekthez, ne pusholj. Az M0 végén mutasd be a tényleges eredményeket, majd várd meg az M1 jóváhagyását.


## 13. Kötelező kóddokumentáció és kommentelés (minden mérföldkő)

- Minden saját Python, C#, SQL, PowerShell és egyéb forrásfájl elején szerepeljen magyar nyelvű modul-/fájlfejléc: cél, felelősség, bemenet, kimenet és releváns korlátozások. Az azonosítók angolul maradnak.
- Minden osztály, függvény, metódus és publikus tulajdonság kapjon dokumentációt; Pythonban docstring, C#-ban XML documentation (`summary`, szükség szerint `param`, `returns`, `exception`). A privát segédfüggvények is legyenek dokumentáltak. A paraméterek mértékegységeit, nullázhatóságát, mellékhatásait, hibáit és invariánsait rögzítsd, ahol releváns.
- Minden érdemi logikai blokk, elágazás, ciklus, algoritmus, küszöbérték, adatbázis-migráció, párhuzamosítási és biztonsági döntés kapjon magyar magyarázó kommentet. A forenzikai döntéseknél indokold, miért történik a művelet, ne csak azt, mit csinál. Egyszerű szintaktikai sorokat nem szükséges értelmetlenül megismételni. Generált és külső forráskódot ne módosíts kommentelés miatt; JSON-ban ne használj érvénytelen kommenteket, helyette kísérő dokumentációt készíts.
- A tesztekben dokumentáld az ellenőrzött követelményt, az előfeltételeket és a várt eredményt. Komplex rekonstrukciós algoritmusnál adj példát és határeseteket a dokumentációban.
- A kód módosításával együtt frissítsd a kommenteket. Ne maradjon félrevezető, elavult komment, ne kerüljön ügyadat vagy titok példákba. Ruff docstring szabályok és C# XML dokumentáció ellenőrzése legyen a CI része a támogatott saját kódra; kézi review ellenőrizze a kommentek tartalmi minőségét is. Minden mérföldkő jelentésében szerepeljen a dokumentáltság ellenőrzése. Hiányos dokumentációval a mérföldkő nem zárható le.

## 14. OCR-first fejlesztési stratégia – kötelező AI kapu

Ez a szakasz elsőbbséget élvez minden korábbi opcionális AI-integrációs javaslattal szemben. Az M0–M9 célja egy önállóan működő, hagyományos OCR-re és determinisztikus képfeldolgozásra épülő rendszer. A hagyományos OCR itt dedikált OCR-programot jelent; egyes motorok (Tesseract LSTM, PaddleOCR) belsőleg neurális hálót használnak, de nem generatív LLM/VLM rendszerek.

- M0: ellenőrizd a Tesseract telepítését, a `hun` és `eng` nyelvi adatokat, FFmpeg-et és az OCR-motorok offline használhatóságát. Hiányzó komponensnél kérj telepítési jóváhagyást.
- M2–M4: OpenCV alapú kivágás, nagyítás, kontraszt és binarizálás; Tesseract CLI vagy adapter valós képeken. Mérd az eredeti és előfeldolgozott cropokat külön. PSM-beállításokat profilban rögzítsd. Másodlagos OCR-ként PaddleOCR vagy Windows OCR csak kompatibilitási, licenc- és offline ellenőrzés után. Windows OCR esetén a magyar nyelv támogatását külön igazold. Egyik motor sem igényelhet felhőkapcsolatot.
- M4: ugyanazon ground truth mintákon hasonlítsd össze a motorokat; rögzíts CER/WER, ékezetek, számok, dátumok, emoji, üres találat, feldolgozási idő, peak RAM, motorverzió és konfiguráció. A tesztjelentésben szerepeljen a hibák konkrét kategóriája, ne csak átlagpontszám. Mock csak unit teszthez, valós integrációs teszt kötelező.
- M5–M9: minden rekonstrukciós, export- és GUI teszt futtatható legyen MiniCPM, Ollama, generatív AI és Whisper nélkül. Ne tölts le ilyen modelleket, ne hozz létre kötelező AI-függőséget, ne használj AI-t a felismert szöveg automatikus kiegészítésére. Az OCR-motor választása felhasználói beállítás; az összevetés nem írhatja felül a nyers eredményt.
- AI kapu: M8 minőségi/integritási kapu, működő kézi javítás, valós OCR benchmark, független teszteredmények és dokumentált hibák szükségesek. Az M9 lezárását követően csak külön felhasználói engedéllyel kezdhető az M10. Elmaradt eredményeknél először hagyományos OCR és layout javítását vizsgáld. AI nélkül is maradjon teljes funkcionalitású a program.
- [ ] **M10 – Opcionális AI OCR és elemzés.** Külön adapter MiniCPM-OCR-HUN-hoz, később opcionális Ollama/Whisper. A baseline-t fagyaszd be; ugyanazon vak tesztkészleten mérd a hozzáadott értéket és a hallucinációkat. Az AI által előállított szöveg csak elkülönített javaslat lehet, forrással, modellverzióval és review státusszal. AI kikapcsolása esetén a teljes hagyományos pipeline változatlanul működjön. Külön jóváhagyás és jelentés kötelező.

## 15. Felhasználói hibajavítás és forenzikai review – kötelező MVP

A kézi javítás nem opcionális AI-funkció, hanem az első használható kiadás alapkövetelménye. Az M1-ben készítsd elő az adatmodellt, M5–M6-ban a review műveleti API-t és CLI-t, M7-ben a teljes grafikus felületet; M8-ban végponttól végpontig validáld.

### Felület és munkafolyamat

- Egymás mellett jelenjen meg az eredeti videó/pontos képkocka és crop, a nyers OCR, valamint a szerkeszthető munkaváltozat. Kattintásra forrásidőre ugrás, nagyítás, előző/következő képkocka és előző/következő ellenőrizendő üzenet. Szöveg szerkesztése billentyűzettel, magyar ékezetekkel és sortörésekkel; az eredeti változat mindig elérhető.
- Javítható mezők: üzenetszöveg, megjelenített dátum/idő, normalizált idő (csak indokolt forrás alapján), feladó címkéje, irány, sorrend, részleges/olvashatatlan jelzés és látható csatolmány leírása. A felhasználó jelölhesse ismeretlennek a nem igazolható adatot.
- Lehessen forráshoz kötött hiányzó üzenetet kézzel felvenni, téves duplikátumot egyesíteni, téves összevonást szétválasztani, téves felismerést kizárni, és sorrendet módosítani. A műveletek ne töröljenek nyers observation rekordot; az összes eredeti forráskapcsolat maradjon meg. Forrás nélküli megjegyzés csak külön vizsgálói annotáció lehet, nem bizonyítékból rekonstruált üzenet.
- Státuszok: `unreviewed`, `needs_review`, `verified`, `corrected`, `unreadable`, `excluded`. Szűrés és számlálók, mentés és jóváhagyás külön művelet; mentett, de nem jóváhagyott javítás ne legyen verified. Legyen lehetőség eredeti értékre visszaállítani új audit eseménnyel. Kilépéskor a mentetlen változásokra figyelmeztess.
- Kötegelt javítás csak előnézettel, kijelölt rekordokon, explicit jóváhagyással és rekordonkénti naplózással. Ne alkalmazz globális automatikus helyesírás-javítást. Az ismételt OCR futás ne írja felül a felhasználó korábbi javításait; konfliktust review sorban mutass.

### Tárolás, API és export

- A review események tartalmazzák: stabil message ID, eseménytípus, mező, előző/új érték, indok, vizsgálóazonosító, UTC, forrásframe/crop, előző és új revízió. Optimistic concurrency: elavult revízió esetén ne írj felül más javítást. Tranzakcióban frissítsd a megjelenített állapotot, FTS indexet és auditot.
- IPC parancsok: `review_update`, `review_approve`, `review_add`, `review_merge`, `review_split`, `review_reorder`, `review_exclude`, `review_revert`, `review_history`. Validált payload, expected_revision és strukturált hiba. A CLI-ben ugyanezek a műveletek tesztelhetőek legyenek. GUI közvetlen SQL írás tilos.
- Exportban legyen választható nyers OCR, aktuális munkaváltozat, csak jóváhagyott változat vagy összehasonlító riport. Alapértelmezett a státusszal jelölt aktuális változat; a nem ellenőrzött üzenetek nem jelenhetnek meg hitelesítettként. A kizárt/olvashatatlan üzeneteket ne rejtsd el nyomtalanul: exportmanifestben dokumentáld a szűrést és darabszámot. A módosítási előzmények külön exportálhatók legyenek.

### Kötelező elfogadási tesztek

- Nyers OCR hibás magyar ékezetének javítása, mentése, újranyitása, jóváhagyása, keresése és exportja; a nyers crop/hash és OCR változatlan.
- Hibás feladó, idő, sorrend javítása; hiányzó forráshoz kötött üzenet felvétele; merge/split két azonos szövegű üzenettel; kizárás és visszavonás; audit hash-lánc ellenőrzése.
- Új OCR futtatás után megmaradó kézi javítás, elavult revízió ütközése, megszakított tranzakció, mentetlen UI módosítás kezelése és szűrt export helyessége.
- Valódi Windows GUI smoke teszt: képkockához ugrás, manuális javítás, mentés, újranyitás és export teljes folyamata. M7/M8 nem zárható le, ha a felhasználó nem képes AI nélkül kijavítani és visszaellenőrizni a felismerési hibákat.
