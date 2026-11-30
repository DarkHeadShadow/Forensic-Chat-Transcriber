# Projektállapot

Utolsó frissítés: 2026-11-30 · Aktuális mérföldkő: **M6 – elkészült, jóváhagyásra (és commitra) vár**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage** (commit `f6d199a`)
- [x] **M2 – Frame pipeline** (commit `11456be`)
- [x] **M3 – Signal layout** (commit `cf8ab90`; valódi Signal-felvételen nem validált, lásd lent)
- [x] **M4 – OCR** (commit `72efc15`, PaddleOCR-összevetés: `3923607`)
- [x] **M5 – Rekonstrukció** (commit `7311fcd`)
- [x] **M6 – CLI, keresés, export, review API** (benne arculati B7; még nincs commitolva)
- [ ] M7 – C# GUI és IPC (benne arculati integráció B1–B6, lásd docs/BRANDING.md)
- [ ] M8 – Benchmark és alpha csomag
- [ ] M9 – Viber/WhatsApp
- [ ] M10 – Opcionális AI (csak külön jóváhagyással, M9 után)

## M6 eredmények

Részletek: [docs/REVIEW.md](docs/REVIEW.md) (kézi javítás, keresés, javítás-átvitel), [docs/EXPORT.md](docs/EXPORT.md) (formátumok, változatok, manifest), szerződések: [contracts/](contracts/).

- **Review műveleti API és CLI** (plan.md 15.): `update`, `approve`, `add`, `merge`, `split`, `reorder`, `exclude`, `revert`, `history`, valamint `list`.
  - Optimistic concurrency.
  - Egy tranzakcióban frissül az állapot, a review esemény, az FTS és az audit.
  - Nyers adat és forráskapcsolat nem törölhető.
  - A mentés nem jóváhagyás: jóváhagyás után `verified` (változatlan) vagy `corrected` (javított) lesz.
  - Az összevonás visszavonható; a többi szerkezeti művelet inverz művelettel állítható helyre.
  - Hiányzó üzenet csak forráshoz kötve vehető fel: meglévő observationnel, vagy képkocka + téglalap alapján, ilyenkor hash-ellenőrzött kivágás készül.
- **Munkaváltozat** (`active_reconstruction`).
  - Új OCR-futás vagy rekonstrukció átveszi a korábbi kézi döntéseket, forrás szerinti párosítással (nem szöveg szerint).
  - Ha a nyers érték megváltozott, `review_conflict` jelzés és `needs_review` státusz.
  - A kézi üzenetek a szomszédjuk mellé kerülnek.
  - A régi rekonstrukció érintetlen marad.
- **Keresés**: FTS5, ékezethűen és ékezet nélkül, `ocr` / `approved` / `pending` forrásjelöléssel; a lekérdezés operátor-injekció ellen védett.
- **Export**: JSON (verziózott séma), CSV (formula injection védelem, opcionális BOM), TXT, statikus HTML.
  - A HTML escape-elt, CSP-vel védett, külső erőforrás nélküli, a jóváhagyott logó beágyazva (**B7**).
  - Változatok: munkaváltozat, nyers OCR, csak jóváhagyott, összehasonlító.
  - Minden üzenetnél: státusz és forrás (evidence SHA-256, frame, PTS, bbox, kivágás és képkocka linkkel és hash-sel, OCR-motor).
  - A kizárások darabszáma mindig dokumentált; a részleges export feltűnően jelölt.
  - A review-előzmények külön fájlba exportálhatók.
- **Manifest és ellenőrzés**: SHA-256 a fájlokról, a manifest lenyomata az `exports` naplóban és az auditban.
  - `verify-export` ügy nélkül is futtatható (a címzettnél); ügy megadásával a manifest módosítását is felismeri.
- **Integritás és biztonság**: INVALID bizonyíték, illetve módosult kivágás vagy képkocka esetén az export tiltott. Létező fájl nem íródik felül; linkelt célmappa elutasítva.
- Migráció: `0006_review.sql` (aktív rekonstrukció, összevonás/szétválasztás/átvitel hivatkozásai, eredeti sorrend, a forrás eredete, a forráskapcsolat törlésének tiltása).

Elfogadási feltételek (plan.md M6 és 15. szakasz):

| Feltétel | Eredmény |
| --- | --- |
| Végponttól végpontig szintetikus videó feldolgozása és manifest ellenőrzése | **Teljesül**, a CLI-n át, mock nélkül, valódi Tesseracttal (`test_m6_end_to_end.py`). A lépések: <br>• case init → ingest → process; <br>• review update/approve, elavult revízió elutasítva; <br>• ékezet nélküli keresés; <br>• export JSON/HTML/CSV/TXT, mind a négy `verify-export` szerint ép, az ügy naplójával egyeztetve; <br>• új OCR-futás után a javítás megmaradt; <br>• hamisított export → 3-as kód; <br>• `verify` → audit lánc ép. |
| Case/ingest/process/verify/export, FTS5, schema | Kész. Az export séma 1-es verziója és a manifest séma a `contracts/` mappában; a tesztek ellenőrzik. |
| HTML/CSV biztonság | Teszt bizonyítja: `<script>` escape-elve, CSP, nincs külső hivatkozás; a képletes cella `'` előtagot kap. |
| 15.: ékezetjavítás → mentés → újranyitás → jóváhagyás → keresés → export; a nyers OCR és a kivágás változatlan | ✔ |
| 15.: feladó, idő, sorrend javítása; forráshoz kötött felvétel; merge/split két azonos „OK”-val; kizárás és visszavonás; audit lánc | ✔ |
| 15.: kézi javítás új OCR után megmarad; elavult revízió ütközése; megszakított tranzakció; szűrt export helyessége | ✔ |
| 15.: mentetlen UI-módosítás, GUI smoke | M7 (felületi követelmény) |

### Fejlesztés közben talált és javított hibák

1. **Összevonás és források.** Az első változat összevonáskor új forráskapcsolatot adott a túlélő üzenethez. Ez az összevonást visszavonhatatlanná tette volna, mert a forráskapcsolat nem törölhető.
   - Javítás: az összevonás nem módosítja a forrásokat; a beolvasztott üzenet forrásai a `merged_into` hivatkozáson át tartoznak a túlélőhöz.
   - Így a `revert` mindkét üzenetet visszaállítja.
2. **Szétválasztás összevonás után.** A szétválasztás csak a saját forrásokat fogadta el, ezért egy téves összevonás nem volt szétválasztással helyreállítható. Javítás: a beolvasztott üzenetek forrásai is választhatók.
3. **Összehasonlító export.** Egy üzenet átsorolása a szegmens többi üzenetének indexét is eltolja, és ezeket „sorrend változott” jelzéssel jelölte. Javítás: a sorrend csak a ténylegesen átsorolt üzenetnél számít változásnak.
4. **Teszt.** Az első end-to-end teszt keresőszava („árvíztűrő”) a szintetikus szókincsben is szerepelt, ezért több találat lett. Egyedi jelölőszóra cseréltem; a kód hibátlan volt.

### Korlátok

- Grafikus felület, mentetlen módosítás figyelmeztetése és kötegelt javítás előnézettel: **M7**.
- Szegmensek összekapcsolása vizsgálói műveletként még nincs; a plan.md 15. szakaszának műveletlistája nem tartalmazza.
- A HTML a kivágásokra relatív linkkel hivatkozik, nem ágyazza be őket.
- Szintetikus adaton validálva; valódi felvételen: M8.

## M5 eredmények

Részletek, algoritmus, példák és határesetek: [docs/RECONSTRUCTION.md](docs/RECONSTRUCTION.md).

- `reconstruction/align.py`: a képkockák elemsorainak illesztése eltolás-kereséssel. Egy eltolás három feltétellel érvényes:
  - tartalmi összeférhetőség (irány, idő, feladó, idézet/csatolmány, magasság; szöveg-hasonlóság);
  - egységes görgetés (Δy);
  - láthatósági ellentmondás hiánya.
  - A szöveg önmagában soha nem von össze; kétértelmű esetben review-jelzés kerül rá.
- Részleges üzenetek egyesítése átfedés szerint; átfedés nélkül `[…]` jelölés és review.
- Szegmenshatár vágásnál, chatváltásnál, M2-hiánynál és nem támogatott felületnél, `segment_break` gappel.
- `reconstruction/pipeline.py`: rekonstrukciós feladat (idempotens, `--resume`).
  - Kimenet: `conversations`, `messages` (sorrend, irány, feladó, szöveg, időbélyeg, jelzések), `message_sources` (minden observation pontosan egyszer: `primary`, `partial` vagy `repeat_view`), valamint FTS ékezethűen és ékezet nélkül.
  - Időbélyeg: a dátumelválasztó és a lábléc alapján, időzóna nélkül. Normalizálás csak teljes dátumból; az időrend-ellentmondás jelzést kap, a sorrend nem változik.
- `0005_reconstruction.sql`: feladathoz kötött szegmensek és üzenetek, rekonstrukciós jelzések, `region_ocr` (a dátumelválasztók OCR-szövege, append-only).
- OCR-lépés: a dátumelválasztókat is felismeri (PSM 7). `OCR_PIPELINE_VERSION = 2`.
- CLI `process`: képkocka → layout → OCR → rekonstrukció; a kimenet szegmens-, üzenet- és review-számot ad.

Elfogadási feltételek (plan.md M5):

| Feltétel | Eredmény |
| --- | --- |
| Arany mintán helyes sorrend | **Teljesül szintetikus mintán** (teljes lánc, mock nélkül, valódi Tesseracttal). Az első szegmens az arany sor rendezett, duplikáció nélküli, összefüggő részlete, le- és visszagörgetés után is. |
| Források | Minden observation pontosan egy üzenet forrása (forrásszám = különböző forrás = observationszám). |
| Nincs hamis összevonás kritikus fixture-ökön | Két, illetve három azonos „OK” külön marad. Azonos szöveg eltérő idővel nem vonódik össze. A chatváltás új szegmens, keveredés nélkül. A periodikus, kétértelmű eset review-jelzést kap. |
| Tesztlista | A B C / B C D ✔ · két azonos OK ✔ · visszagörgetés ✔ · dátumváltás ✔ (a második nap 2026-11-29 dátumot kap) · chatváltás ✔ |

### Fejlesztés közben talált és javított hibák

1. **Lábléc a törzsszövegben (M3-hiba, az M5 arany mintán derült ki).** Keskeny buboréknál (például „OK”) a külön sorban álló lábléc a legszélesebb sor. A bal széle ezért egybeesik a szövegével, és a „leválás” próba nem teljesült, így a törzs OCR-je „OK
10:15 ✓✓” lett.
   - Javítás: a jobbra zárt utolsó sor lábléc, ha a bal felének (az idő számjegyeinek) magassága legfeljebb a legmagasabb törzssor 0,9-szerese (`footer_small_frac`). A pipák magasabbak a számjegyeknél, ezért a teljes sor magassága nem jó mérce.
   - Az adapter verziója 0.2.0 lett.
   - Új regressziós teszt: 4 szöveg × 2 irány.
2. **Kétértelműség-szabály.** Az első változat csak a pontszám-különbséget nézte. Periodikus, azonos üzeneteknél ez csendesen döntött.
   - Javítás: kétértelmű az illesztés akkor is, ha egy másik, valódi görgetést feltételező, erős eltolás is érvényes.
   - Az ezt mérő egységteszt eredetileg rossz forgatókönyvre épült; a periodikus esetre cseréltem.

### Korlátok

- Csak az előző képkockához illeszt: közös elem nélkül új szegmens indul. Szegmensek összekapcsolása, kézi összevonás és szétválasztás: review műveleti API, **M6**.
- Relatív dátum („Ma”, „Tegnap”) nem normalizálódik.
- Hibásan olvasott idő duplikációt okozhat (de hamis összevonást nem).
- Szintetikus felvételen mérve; valódi Signal-felvételen nem validált.

## M4 eredmények

Részletek, mérések és korlátok: [docs/OCR.md](docs/OCR.md); benchmark-jelentés: [benchmark/reports/ocr-2026-11-29.md](benchmark/reports/ocr-2026-11-29.md).

Megjegyzés: a PaddleOCR-integrációt és a 120 mintás összevetést egy másik munkamenet készítette (2026-11-29 23:02–23:42). A teljes, 1800 mintás futás is lefutott; az eredményt ez a munkamenet ellenőrizte és dokumentálta.

- Semleges `OcrEngine` interfész; **Tesseract 5.5.3** (LSTM, `hun+eng`, `tessdata_fast`) mint baseline.
- Előfeldolgozás (az eredeti kivágás változatlan): polaritás-normalizálás, kontrasztnyújtás, háttérszínű keret; összehasonlító változatok; **emoji/piktogram letakarása és jelölése** (nincs kitalált karakter).
- OCR-feladat a layout buborék-alrégióin (törzs, feladó, lábléc, idézet).
  - Minden kísérlet megmarad (append-only), modell-lenyomattal, beállítással és a származtatott kép lenyomatával.
  - Szódobozok a képkocka koordinátáiban.
  - Review-jelzések: üres, alacsony bizonyosság, bizonytalan szó, piktogram, motorhiba.
- CLI: `process` → képkocka + layout + OCR; `--lang hun,eng`, `--ocr-engine tesseract`.
- Benchmark-futtató és jelentés (CER/WER nyers és normalizált, kategóriánként, ékezet, kitalált szöveg, idő, csúcsmemória).

Elfogadási feltételek (plan.md M4):

| Feltétel | Eredmény |
| --- | --- |
| Motorverziók és hash-ek | Minden kísérletnél rögzítve; a profil rögzíti az elvárt modell-lenyomatot. |
| HU ékezetes minták | 1800 mintás benchmark, alapértelmezett `gray_norm`: **CER 0,40%** (normalizálva 0,19%), **ékezet 6015/6030**. Végponttól végpontig (magyar Signal-szerű videó): törzs 9/9, lábléc 9/9, feladó 5/5 pontos, ékezet 64/64. |
| Offline futás | Helyi motor és nyelvi adat, hálózati kód nincs; hálózat nélküli gépen ellenőrzés: M8. |
| Hibás modell kezelése | Hiányzó nyelv, sérült modell, eltérő lenyomat – strukturált hiba, valódi Tesseracttal tesztelve. |
| Motorok összevetése | **Kész:** Tesseract és PaddleOCR valódi motorral, azonos 1800 mintán (`gray_norm`). Tesseract CER 0,40% / ékezet 6015/6030 / 206 ms / 45 MiB; PaddleOCR CER 1,90% / ékezet 5464/6030 / 989 ms / 551 MiB, de a számokban jobb (0% vs 0,72%). Alapértelmezés: Tesseract; a PaddleOCR választható. A Windows OCR kizárva (nincs magyar nyelv). |

### Fejlesztés közben talált és javított hibák

1. **TSV-kimenet:** a Tesseract a `tsv` konfigurációs nevet egyedi nyelvi adatmappával nem találja, és **csendben** sima szöveget ad. Javítás: `-c tessedit_create_tsv=1`.
2. **Kitalált szöveg üres buborékra:** az előfeldolgozás 255-ös fehér kerete mesterséges élt hozott létre, amelyből a motor szöveget „olvasott” (6/6). Javítás: kontrasztnyújtás és háttérszínű keret.
3. **Emoji:** csak-emoji buborékra kitalált szöveg. Javítás: piktogram-maszkolás méret- és sűrűségszűrővel, a mérethez arányos takarással.
4. **Túl érzékeny maszkolás:** a színaltömörítés okozta színes betűszegélyt (8–15 px) emojinak vette, és betűket takart le. Javítás: méret- és sűrűségküszöb.
5. **A feladónév színes betűit letakarta.** Javítás: a feladócímke-régióban nincs maszkolás.
6. **Csendes nyelvkiesés:** sérült magyar modellnél a Tesseract angollal fut tovább, 0-s kóddal. Javítás: a hibakimenet figyelése, strukturált hiba.
7. **Tesztgenerátor:** a hosszú magyar sorok kilógtak a buborékból (nem tördelt). Javítás: tördelés; ez nem a felismerő hibája volt.
8. **Alapértelmezett változat:** a benchmark szerint a 2× nagyítás ront, és csak-emojira szöveget talál ki. A bizonyosság-alapú választás ilyenkor a kitalált szöveget preferálná. Döntés: egyetlen `gray_norm` változat.

## M3 eredmények

Részletek, algoritmus, mérések és korlátok: [docs/LAYOUT.md](docs/LAYOUT.md); profil: [profiles/signal/README.md](profiles/signal/README.md).

- `signal-android` layout-adapter, világos és sötét témára. Felismeri:
  - a fejlécet, a nézetablakot és a beviteli sávot;
  - a buborékokat, irányukkal és csonkoltságukkal;
  - a buborékok alrégióit: szövegsorok, idézet (alrégió, nem önálló üzenet), lábléc, feladócímke, reakció, csatolmány, avatar;
  - a dátumelválasztókat.
- Generikus adapter: nem talál ki buborékot, `generic` állapotot és figyelmeztetést ad.
- `process --profile signal-android`: a képkocka-lépés után a layout-feladat is lefut (idempotens, `--resume`, megszakítható). A képkocka-PNG hash-ét használat előtt ellenőrzi. Eredmény: `frame_layouts`, `observations` (kivágott PNG + hash), `layout_regions` (`0003` migráció).
- `verify`: a buborék-kivágásokat is ellenőrzi.
- Profilrendszer (`profile.py`): kiválasztás + adapter + layout-beállítás egy fájlban, szigorú betöltéssel.
- Közös feladat-életciklus (`jobs.py`); a képkocka-lépés is erre épül.
- Kiválasztás-ROI (`roi_top_frac`/`roi_bottom_frac`): Signalnál a nem görgő fejléc és beviteli sáv kimarad. A valós átfedés így 0,38–0,40 helyett 0,52 (cél: 0,5).
- Mérő modul (`layout/evaluate.py`): bbox/irány/csonkoltság/alrégió számláló és nevező, az M8 benchmarkhoz is.

Elfogadási feltételek (plan.md M3):

| Feltétel | Eredmény |
| --- | --- |
| Annotált fixture-ökön bbox/irány mérés | **Teljesül szintetikus mintán.** 72 képernyő: 402/402 buborék, 0 téves, átlagos IoU 0,989, irány és csonkoltság 402/402. Tömörített videóból (128 képkocka): 700/700, 0 téves, irány 700/700, csonkoltság 699/700. |
| Az `unsupported` állapot nem hamis pozitív | **Teljesül:** 7 idegen felület (zaj, színsáv, dokumentum, beállítás-lista, buborék nélküli lista, tapétás chat, fénykép) mind `unsupported`, 0 buborék; fekvő tájolás `unsupported`. |

Tesztlista: több felbontás ✔ (720/1080/1440) · betűméret ✔ (0,85/1,0/1,3) · csoport ✔ (avatar, feladócímke) · ismeretlen felület ✔.

### ⚠ A legfontosabb korlát

**Valódi Signal-felvételen nem validált.** A tesztadat nyilvános képernyőképek alapján közelített, szintetikus felület. A felismerő és a generátor ugyanarra a modellre épül, ezért a fenti számok felső becslések. Jogszerűen anonimizált vagy erre a célra, mesterségesen készített valódi Signal-felvételek nélkül a valós pontosság nem állítható.

### Fejlesztés közben talált és javított hibák (a mérések alapján)

1. Háttérbecslés: nagy betűméretnél a kék buborék lett a „háttér”. Javítás: a szélső margósávokból becsül.
2. A „háttérarány” próba sűrű chatnél hamisan `unsupported`-ot adott. Javítás: a margósávok egyszínűségét vizsgálja.
3. A morfológiai zárás a reakció-pirulát a buborékba olvasztotta. Javítás: kontúr-alapú lyukkitöltés.
4. Az élsimított buborékszél hamis szövegsávot adott; az OpenCV-erózió a kivágás szélén nem erodált. Javítás: befelé erodált belső terület, külső háttér-feltételezéssel.
5. A sűrű bekezdést hamisan csatolmánynak vette. Javítás: alrégió-keresés zárás nélkül.
6. A lábléc csak magasság alapján hibás volt. Javítás: pozíció alapú (jobbra zárt) szabály.
7. Tömörített videón egy levágott buborék reakció-pirulája buboréknak, a buborékél gyűrűzése reakciónak látszott. Javítás: reakciónyi elem nem buborék, és a buborékél környezete kimarad a reakciókeresésből.
8. Pontosítás egy korábbi állításomhoz: a nem görgő fejléc miatti átfedés-torzulás **nem** okozott elmaradt hiányt (a próbavideón mindkét profil jelezte), csak pontatlan átfedést; ezt a ROI javítja.

## Tesztek (2026-11-30, `scripts\test.ps1` → 0)

| Ellenőrzés | Eredmény |
| --- | --- |
| pytest | **270 sikeres, 1 kihagyva** (271 teszt), 15 subteszt – FFmpeg-gel, Tesseracttal és PaddleOCR-ral együtt futtatva |
| ↳ kihagyva | `test_symlink_rejected` (fejlesztői mód nélkül nem hozható létre link; a junctiont a `test_junction_parent_rejected` lefedi) |
| ↳ M6 | `test_review.py` (12), `test_export.py` (10), `test_m6_end_to_end.py` (teljes CLI-lánc) |
| ↳ M5 | `test_reconstruction_align.py` (12 eset), `test_m5_reconstruction.py` (teljes lánc arany mintán), `test_layout_signal.py::test_narrow_bubble_footer_separated` (8 eset) |
| ↳ M4 egységtesztek | `test_ocr_units.py`, `test_paddle_units.py`: CER/WER, NFC, kategóriák, előfeldolgozás, profil-pin, Paddle modellfájl-hash és hibás/hiányzó fájl |
| ↳ M4 integráció | Tesseract valódi motoros tesztek; `test_m4_paddle.py` valódi PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 környezetben, helyi modellekkel |
| ruff (D, S, BLE) | hibátlan (src, tests, benchmark) |
| mypy (strict) | hibátlan, 61 forrásfájl |
| dotnet | kihagyva (nincs `FCT.sln` – M7) |
| OCR-benchmark | Tesseract: 1800 × 5 változat; PaddleOCR: 1800 × `gray_norm` (1793 s); 120 mintás közvetlen részhalmaz is. |

Dokumentáltság: minden új modul magyar fejléccel, minden függvény/osztály/teszt magyar docstringgel; az SQL migrációk kommentezve; a profilok leírva (`profiles/*/README.md`); `docs/OCR.md`, `docs/RECONSTRUCTION.md` (példák és határesetek), `docs/REVIEW.md`, `docs/EXPORT.md`; a JSON-szerződések `$comment` leírással (`contracts/`).

## Ismert korlátok és kockázatok

- **Valódi felvételen nem validált** sem a layout, sem az OCR (2026-11-29: nincs felhasználható valódi Signal-minta). Az OCR-mérés Windows-betűkkel készült; az Android Roboto betűje nem volt mérhető.
- A Windows OCR kizárva (nincs magyar nyelv). A PaddleOCR profil-pinjei (det/rec) opcionálisak, nincsenek beállítva.
- Rekonstrukció (M5): lásd fent, „Korlátok”.
- Több előfeldolgozási változatnál a bizonyosság-alapú választás üres régiónál a kitalált szöveget részesítheti előnyben – ezért alapértelmezés az egyetlen `gray_norm`.
- Emojit tartalmazó feladónévnél az emoji nem jelölt; generikus profilban nincs OCR-régió.
- Layout (M3): tapéta, színátmenetes buborék, fekvő tájolás, kijelzőfotó nem támogatott; 10 dp alatti szelet, 18 dp alatti csatolmány-csík, levágott avatar nem jelölt; automatikus profilfelismerés nincs.
- Korábbi mérföldkövekből: ACL, audit lánc vége, dekódolási limitek, licencek (FFmpeg GPL build, PyAV beépített FFmpeg) – nyitott, dokumentált.

## Következő lépés

1. Az M6 jóváhagyása és commitja (jóváhagyással).
2. M7 – C# WPF GUI és IPC (benne arculati B1–B6) – külön jóváhagyással indul. Előfeltétel: .NET SDK telepítése (jóváhagyandó függőség).
