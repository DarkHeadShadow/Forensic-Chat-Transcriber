# Projektállapot

Utolsó frissítés: 2026-12-30 · Aktuális mérföldkő: **M10 lezárva (2026-12-01, felhasználói döntés). A mért modell a vak készleten nem ad hozzáadott értéket; az AI alapból kikapcsolt. Minden tervezett mérföldkő (M0–M10) kész.**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage** (commit `316e6cf`)
- [x] **M2 – Frame pipeline** (commit `5ece347`)
- [x] **M3 – Signal layout** (commit `4f3662d`; valódi Signal-felvételen nem validált, lásd lent)
- [x] **M4 – OCR** (commit `888e1ca`, PaddleOCR-összevetés: `6f7188e`)
- [x] **M5 – Rekonstrukció** (commit `ce4be40`)
- [x] **M6 – CLI, keresés, export, review API** (commit `9ebe3ba`)
- [x] **M7 – C# GUI és IPC** (commit `6aec07c`)
- [x] **M8 – Benchmark és alpha csomag** (commit `6cf7dee`; a VM-es offline telepítési teszt és a valódi DPI-ellenőrzés kézi lépés)
- [x] **M9 – Viber/WhatsApp** (commit `40ad2c9`, második kör `8426ddb`, harmadik kör: lásd git log; **lezárva dokumentált korláttal**. Független v3 mérés: Viber 98,0%, WhatsApp 96,3% recall, 0 téves összevonás)
- [x] **M10 – Opcionális AI OCR** (2026-12-01, lezárva; commit: lásd git log. MiniCPM-OCR adapter, elkülönített javaslatok, mérés: docs/AI.md)

## Első próba valódi felvételen (2026-12-30)

Egy valódi Signal-felvétel 90 másodperces részletén talált hibák javítva (adapter 0.3.2, `RECON_VERSION = 5`; CHANGELOG, docs/RECONSTRUCTION.md). A szegmensek száma 279-ről 51-re csökkent.

- Referencia-átirat nincs, a pontosság és a teljesség nincs mérve; a teljes felvétel az új kóddal nem futott.
- Tesztek: 443 sikeres, 8 kihagyva, 1 sikertelen (`test_m5_reconstruction::test_gold_reconstruction`, a módosítások előtt is elbukott). A lenti „Tesztek” szakasz a 2026-12-01-i állapot.

## M10 – opcionális AI OCR (2026-12-01)

A felhasználó 2026-12-01-én engedélyezte (az M9 lezárása után). Részletek: [docs/AI.md](docs/AI.md), [ADR 0004](docs/adr/0004-ai-local-runtime.md).

| Elem | Hol |
| --- | --- |
| MiniCPM-OCR adapter a helyi Ollamán (csak loopback, nincs letöltés, determinisztikus, verziózott prompt) | `ai/local_endpoint.py`, `ai/minicpm.py` |
| Gyanújelzések (ismétlés, prompt-visszhang, üres OCR melletti szöveg, túl hosszú, csonkolt) | `ai/guards.py` |
| Elkülönített javaslatok, átvétel csak vizsgálói döntéssel (review „update” + döntés egy tranzakcióban) | `ai/suggestions.py`, `0007_ai_suggestions.sql` |
| CLI / IPC / GUI | `ai …`, `ai_*`, AI menü (alapból ki) + panel |
| Befagyasztott baseline, mérés | `benchmark/baseline/m9-baseline.json`, `benchmark/run_ai_benchmark.py` |

**Eredmény (vak e2e készletek, 393 üzenet):**

| | MiniCPM-OCR | Baseline |
| --- | --- | --- |
| CER | 2,47% | 0,11% |
| AI jobb / rosszabb / azonos | 0 / 177 / 216 | – |
| Kitalált szó | 11,3% | 0,3% |

- A modell rendszeresen elrontja a magyar ő/ű ékezetet.
- Üres kivágásra mind a 12 esetben szöveget talált ki; ezt a gyanújelzés mind a 12-ben jelezte.
- Ajánlás: a nem magyarított modell magyar chatre nem ajánlott, az AI alapból kikapcsolt marad.

**Szabad kiadás (ADR 0005, 2026-12-01):** Apache-2.0; a PyAV és az ffmpeg külön, opcionálisan letöltendő komponens (rögzített SHA-256). Telepítő lefordítva (`dist/FCT-0.1.0a1-setup.exe`), új PyAV-mentes csomag megépítve. A telepítő a fejlesztői gépen és Windows Sandboxban (tiszta Windows 11, hálózat nélkül és hálózattal) kipróbálva; külső előfeltétel: .NET 10 Desktop Runtime és Tesseract. Nyitott kézi lépések: DPI-ellenőrzés, TMview/WIPO/SZTNH névkeresés. Licencjogász bevonása nélkül (a felhasználó döntése).

**Döntés (ADR 0004, a felhasználó 2026-12-01-én elfogadta):**
- A helyi futtatót a kliens loopback HTTP-n éri el. Ez az egyetlen kivétel az ADR 0003 hálózati importtilalma alól.
- A hagyományos lánc az AI-modult nem tölti be; ezt teszt igazolja.

## M9 harmadik kör (2026-12-01)

A hangolás csak a v2 *hangolási* részén történt, a független mérés új, sosem futtatott v3 készleten, egyetlen futással. Részletek: [docs/BENCHMARK.md](docs/BENCHMARK.md), 9. szakasz.

| Javítás | Hol |
| --- | --- |
| Viber dátumbuborék: az OCR a buborék belső dobozát olvassa (a lekerekített szél nem ad szemetet); a dátumbuborék kitöltési aránya legalább 0,6, így a csak időt tartalmazó sor nem dátum | `layout/signal_android.py` (`_date_separators`) |
| Az eltérő dátum gyenge illesztési jel (0,1), nem tiltás, mert az OCR dátumhibája ne bontsa szét a beszélgetést | `reconstruction/align.py` |
| Világos WhatsApp-idézetdoboz: a lyukakat a tapétaszűrés előtti maszkon keressük, és csak buborékméretű komponensen belül adjuk hozzá | `layout/signal_android.py` (`_add_enclosed_holes`) |
| A levágott utolsó sor se címke, se törzs (a `first_cut` párja) | `layout/signal_android.py` |
| Benchmark: v3 készletek (magok 9200+, 9700+) | `benchmark/run_e2e_benchmark.py` |

**Eredmény (független v3 készlet, 30 videó messengerenként):**

| | WhatsApp v3 | Viber v3 | Cél |
| --- | --- | --- | --- |
| Recall | 96,3% (387/402; CI 93,9–97,7%) | **98,0%** (394/402; CI 96,1–99,0%) | >98% |
| Téves összevonás | 0/417 | 0/410 | <0,1% |
| Téves szétválasztás | 3,7% | 2,0% | – |
| CER | 0,19% | 0,08% | <2% |

- Minden maradék hiba szegmenstörés: a WhatsAppnál 3, a Vibernél 2 videó esik két szegmensre. Üzenet nem vész el.
- A v2 hangolási részén mindkét messenger 100%-os, a v2 vak rész nem változott (WhatsApp 96,5%, Viber 93,2%). A WhatsApp-javítások tehát nem általánosítanak.
- Signal-regresszió (`e2e-v1`, 30 videó): minden pontossági mérőszám azonos az M8-cal.
- Minőségkapu (`scripts\test.ps1`): lásd „Tesztek”.

## M9 második kör (2026-12-01)

A v1 vak hibaosztályainak javítása, mérés új, független készleten (`e2e-whatsapp-v2`, `e2e-viber-v2`). Részletek: [docs/BENCHMARK.md](docs/BENCHMARK.md) 8. szakasz.

| Javítás | Hol |
| --- | --- |
| Illesztéshez tartalmi bizonyíték kell (szövegegyezés vagy azonos idő); szöveg nélküli csonkolt darab egyedül nem igazol folytonosságot | `reconstruction/align.py` |
| Az elveszett vezető számjegyű idő („1:31” ↔ „11:31”) nem kemény ellentmondás; az üzenet ideje a nézetek többségi ideje | `align.times_conflict`, `pipeline._entity_time` |
| Ékezet nélküli szövegösszevetés (az OCR „Üzenet” ↔ „Uzenet”, „ő” ↔ „6” tévesztése) | `align.normalize_text` (csak összevetéshez) |
| Viber: a külső idő keresésében a keskeny élmaradék nem csoport, az idő a legalsó sorsáv | `layout/signal_android.py` |
| WhatsApp/Viber: feladócímke csak színes sor lehet (a szürke lábléc melletti fehér törzssor nem) | `layout/signal_android.py` |
| A levágott alsó élig érő egyetlen sor se címke, se törzs (csonka, összefolyt sorok) | `layout/signal_android.py` |
| Benchmark: `--dataset-version`, v2 készletek új magokkal | `benchmark/run_e2e_benchmark.py` |

**Eredmény (független v2 készlet):**

| | WhatsApp v2 vak | Viber v2 hangolási | Viber v2 vak |
| --- | --- | --- | --- |
| Recall (cél >98%) | 96,5% (v1: 91,4%) | 94,4% | 93,2% (v1: 87,5%) |
| Téves összevonás (cél <0,1%) | 0 (v1: 3) | 0 | 0 |

- A téves összevonás megszűnt; a maradék hiba szétválasztás (több szegmens, üzenet nem vész el).
- A recall-cél nem teljesül. A Viber a v2 *hangolási* részén is gyenge: a Viber-modell a v1 készletre illeszkedett.
- **Signal-regresszió:** a második kör első változata a Signal `e2e-v1` 27. videóját két szegmensre bontotta. Az ok: a levágott idézet csonka sora törzsszöveg lett. A javítás után minden pontossági mérőszám ismét azonos az M8-cal (100% recall, 0 összevonás, CER 0,13%).

## M9 eredmények

**Hatókör** (plan.md 9.: „Adapterenként külön fixture és benchmark; Signal regresszió kötelező”): `whatsapp-android` és `viber-android` profil és adapter, szintetikus generátor, adapterenkénti layout-fixture-mátrix, integrációs teszt és e2e benchmark. Telegram, Messenger, PDF: későbbi mérföldkő. AI: nincs (M10, külön jóváhagyással).

| Terület | Mi készült |
| --- | --- |
| Adapterek | `layout/whatsapp_android.py`, `layout/viber_android.py`: a Signal-adapter módszere konfigurációs kapcsolókkal (tapéta, tömör fejléc, soron belüli / külső lábléc, dátum-pirula). Alapértékben minden kapcsoló KI, ezért a Signal viselkedése változatlan. Leírás: [docs/LAYOUT.md](docs/LAYOUT.md) 5. szakasz, `profiles/whatsapp/README.md`, `profiles/viber/README.md`. |
| Viber forráskapcsolat | Az idő a buborékon kívül áll; az observation befoglalója (a forráskivágás) a buborékot és az időt együtt tartalmazza. |
| Képkocka-kiválasztás | `motion_flatten_delta` (WhatsApp: 24): háttérkisimítás közös háttérszinttel az eltolásbecslés előtt. A statikus tapéta különben „nulla eltolást” adott. Kikapcsolt állapotban a kulcs nem kerül a lenyomatba (a Signal-lenyomat változatlan). |
| OCR | A törzsbe eső (soron belüli) lábléc letakarása (`masked_regions`). A lábléc piktogram-maszkolás nélkül fut (a kék pipa takarása az utolsó számjegyet is elrontotta). `OCR_PIPELINE_VERSION = 3`. |
| Rekonstrukció | Hónapnevű teljes dátum (HU/EN, ékezetfüggetlen); a hiányzó idő pótlása az entitás másik nézetéből; kettőspont nélkül olvasott idő („935” → 9:35); csonkolt darab illesztése azonos idővel és erős teljes-szöveg egyezéssel; a 3 betűnél rövidebb OCR-sor nem „megbízható” sor. `RECON_VERSION = 3`. |
| GUI, CLI | Profillista: `signal-android`, `whatsapp-android`, `viber-android`, `generic`. |
| Benchmark | `run_e2e_benchmark.py --messenger whatsapp|viber`; készletek `e2e-whatsapp-v1`, `e2e-viber-v1` (30–30 videó, hangolási/vak felosztás). |

### Mérések

Layout-mátrix (48 képernyő adapterenként, tömörítés nélkül):
- **WhatsApp:** 282/282 buborék, 0 hamis, irány és csonkoltság 282/282.
- **Viber:** 264/266 buborék (2 db 10–11 dp-es szélső szelet maradt ki), 0 hamis, irány és csonkoltság 264/264.

E2E benchmark ([docs/BENCHMARK.md](docs/BENCHMARK.md) 7. szakasz):

| | WhatsApp hangolási | WhatsApp vak | Viber hangolási | Viber vak |
| --- | --- | --- | --- | --- |
| Recall (cél >98%) | 99,2% | **91,4%** | 100% | **87,5%** |
| Téves összevonás (cél <0,1%) | 0/265 | **3/143** | 0/269 | 0/149 |
| Irány / sorrend | 100% / 100% | 100% / 100% | 100% / 100% | 100% / 100% |
| CER | 0,56% | 0,75% | 0,29% | 0,28% |
| Forráslefedettség | 100% | 100% | 100% | 100% |

**A vak részhalmazon a recall- és a téves összevonási cél nem teljesül.** A hibák a rekonstrukció OCR-hibatűréséből erednek, nem a layoutból (0 hamis és 0 kimaradt buborék):
1. gyengén igazolt (csak szöveg nélküli darabbal alátámasztott) illesztés elfogadása;
2. elveszett első számjegyű idő („1:31”) mint kemény ellentmondás;
3. „ő” ↔ „6” OCR-csere a sorhasonlóság küszöbén.

A javításuk után **új vak készlet** (`e2e-*-v2`) kell, mert a jelenlegi vak hibáit a diagnózis során megvizsgáltuk.

**Signal-regresszió:** a teljes `e2e-v1` újrafuttatva a végső kóddal; minden pontossági mérőszám azonos az M8-cal (100% recall és precision, 0 téves összevonás, CER 0,13%).

### A hangolási részen talált és javított hibák

| Hiba | Javítás |
| --- | --- |
| A statikus tapéta előtt a fázis-korreláció „nulla eltolást” adott, ha kevés buborék látszott → hamis szakadás | háttérkisimítás közös háttérszinttel (`motion_flatten_delta`) |
| A tapéta vonalai a maszkban; a kép szélén és páros elemmel a nyitás eltolódott (a fejléc „lecsúszott”) | nyitás 0 értékű szegéllyel, páratlan elemmel |
| A tömör fejléc a levágott buborékkal zárt területet alkotott; a sötét idézet „kinyitotta” a levágott buborékot | a fejléc a lyukkitöltés előtt kimarad, a nézetablak szélső sorai a kitöltés idejére zártak |
| Tapétavonal kötötte a reakció-pirulát a buborékhoz; a leválasztás a buborék jobb végét is levágta | oszloponkénti mag-sortartományhoz vágás, csak ha a mag a komponens fele |
| A rövid, egysoros buborék „reakció méretű” volt (WhatsApp), illetve keskenyebb a minimumnál (Viber); a levágott avatar „buborék” lett | `reaction_shape_max_h_dp`, Viber `min_bubble_w_dp` / `min_partial_w_dp` |
| A buborék széléhez tapadó mintamaradék hamis „sort”, illetve „láblécet” adott; a résben ülő minta megnyújtotta a befoglalót | 2,5 dp alatti sor / csoport elvetése, a szélső keskeny sorok levágása (csak tapétánál) |
| A minimumnál alacsonyabb, szélen elfogadott jelölt nem lett csonkolt | ilyen jelölt mindig csonkolt (általános szabály) |
| Viber: a külső lábléc keresésében abszolút és relatív koordináta keveredett; a buborék élsimított oszlopa lett a „legközelebbi” csoport | javított távolság, a buborék 2 dp-es környezetének kizárása |
| OCR: a kék pipa piktogram-takarása az utolsó számjegyre is rácsúszott | a láblécben nincs piktogram-maszkolás |
| Rekonstrukció: egyetlen OCR-hibás „megbízható” sor; a legjobb nézet idő nélkül; kettőspont nélküli idő | lásd a fenti táblázat „Rekonstrukció” sorát |

### Korlátok

- **Valódi WhatsApp- és Viber-felvételen nem validált**: a modellek nyilvános képernyőképek alapján közelítettek, a generátor és a felismerő ugyanarra a modellre épül.
- A vak célértékek nem teljesülnek (lásd fent).
- A WhatsApp csúcsmemóriája ~245 MiB (Signal ~160 MiB): a leválasztás oszloponkénti tömbjei miatt.
- Nincs modellezve: WhatsApp rendszerüzenetek, hangüzenet, matrica, szavazás, csoportos avatar; Viber reakció, egyedi háttér.
- Az alpha csomag (M8) a Signal-profilra készült; a WhatsApp/Viber-profilok a következő csomagba kerülnek.

## M8 eredmények

Részletek:
- [docs/BENCHMARK.md](docs/BENCHMARK.md) (módszertan), [benchmark/reports/e2e-2026-11-30.md](benchmark/reports/e2e-2026-11-30.md) (mérés);
- [docs/release/alpha-gate-2026-11-30.md](docs/release/alpha-gate-2026-11-30.md) (release gate);
- [docs/RELEASE.md](docs/RELEASE.md) (alpha csomag, korlátok), [docs/USER_GUIDE.md](docs/USER_GUIDE.md), [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md) (licencek, SBOM).

- **Független tesztkészlet** (`e2e-v1`): 30 determinisztikus, szintetikus Signal-szerű videó, 414 annotált üzenet.
  - Változik: felbontás, téma, betűméret, csoport, nyelv, idézet/csatolmány, dátumváltás, két azonos „OK”, görgetési minta.
  - Felosztás videónként: 20 hangolási és 10 vak videó.
  - Forrásalapú párosítás az igazsághoz; minden arány számlálóval, nevezővel és Wilson-intervallummal.
- **Eljárás:** a hibákat csak a hangolási részen kerestük és javítottuk; a vak részhalmaz a végleges kóddal, egyszer futott.
- **Release gate** (`scripts/release_gate.py`):
  - kritikus csoportok: integritás, provenance, offline, XSS/CSV, ismétlődő üzenet, kézi javítás, desktop és GUI smoke;
  - a kihagyást csak indokolt engedélylista fogadja el;
  - a célértékeket a benchmark adja.
- **Offline bizonyítás:** a motorban nincs hálózati modul, és a teljes munkafolyamat letiltott hálózattal is lefut (`test_m8_offline.py`).
- **Licencek, SBOM:** `scripts/generate_sbom.py` → CycloneDX SBOM és licencjegyzék. Megjelölt, jogi döntést igénylő tételek: GPL-es ffprobe; a PyAV beépített FFmpeg-jének LGPL/GPL-ellentmondása.
- **Alpha csomag** (`scripts/build_alpha.py`, helyben, publikálás nélkül): `dist/FCT-0.1.0a1.zip`, 112 MiB, 1960 fájl, SHA256SUMS.
  - Tartalma: saját Python, a RECORD szerint hash-ellenőrzött futásidejű könyvtárak, profil-lenyomattal ellenőrzött nyelvi adatok, FCT.exe, dokumentáció, szintetikus minta.
  - Önellenőrzés: `FCT-check.cmd`.
- **GUI smoke kiegészítés:** export a Mentés párbeszédablakon át, majd manifest-ellenőrzés (plan.md 15.: „…újranyitás és export teljes folyamata”).
- **Verzió:** fct_engine `0.1.0a1`, FCT.exe `0.1.0-alpha.1`.

Mérés (szintetikus felület – felső becslés; teljes készlet, 30 videó):

| Mérőszám | Vak (10 videó) | Összes (30 videó) | Cél |
| --- | --- | --- | --- |
| Üzenet-recall | 100% (137/137; CI 97,3–100%) | 100% (414/414; CI 99,1–100%) | >98% |
| Precision | 100% (137/137) | 100% (414/414) | – |
| Téves összevonás | 0/137 (CI 0–2,7%) | 0/414 (CI 0–0,9%) | <0,1% |
| Sorrend / irány | 100% / 100% | 100% (384/384) / 100% (414/414) | >99% |
| Idő / teljes dátum | 100% / 100% | 100% / 100% (146/146) | – |
| CER (teljesen látott) | 0,19% | 0,13% (21/16 550) | <2% |
| Forráslefedettség | 100% | 100% (420/420) | 100% |
| Két azonos „OK” külön | 5/5 | 15/15 | – |
| Csúcsmemória / idő | 154 MiB / 11,7 s átlag | 159 MiB / 11,4 s átlag | – |

A téves összevonás 0/414. A 95%-os intervallum felső határa (0,9%) miatt a <0,1%-os cél ekkora mintán **statisztikailag nem igazolható**; nagyobb, valódi mintán kell újramérni.

Elfogadási feltételek (plan.md M8):

| Feltétel | Eredmény |
| --- | --- |
| Független tesztkészlet, mérési jelentés | ✔ e2e-v1, vak részhalmazzal; jelentés JSON + Markdown |
| Offline telepítés teszt VM-ben | **Részben.** A csomag tiszta környezetben (a `.venv` és a repository nélkül, ékezetes útvonalon) kicsomagolva és önellenőrizve: minden `[OK]`; a csomagolt GUI betölti az ügyet. **Valódi, hálózat nélküli VM-ben nem futott** – ahhoz rendszergazdai jog és felhasználói döntés kell (docs/RELEASE.md 4.). |
| Függőséglicencek | ✔ SBOM + jegyzék; két tétel jogi döntést igényel |
| Dokumentáció | ✔ felhasználói útmutató, kiadási leírás, benchmark-módszertan |
| Inno Setup csak jóváhagyott csomagolásnál | Nem készült (kicsomagolható mappa + ZIP) |
| Release gate teljesül vagy az alpha korlátok jelöltek; nincs automatikus publikálás | ✔ a kritikus kapu teljesül; a korlátok a RELEASE.md-ben; semmi nem publikált |

### A benchmark által feltárt és javított hibák (hangolási rész)

1. **Hamis dátumelválasztó.** A nézetablak szélén egy 2×9 px-es szilánkot a layout dátumnak vett, ami szegmenstörést okozott. Javítás:
   - a dátumnak minimális szélessége van, és nem érintheti a nézetablak szélét;
   - a dátum nem vesz részt a láthatósági próbában.
2. **A teljes dátum két régióra esett.** A „2026. 11. 28.” szavai közti köz miatt két régió lett, így a normalizálás elmaradt (30%). Javítás: az egy sorba eső szavak összevonása. Eredmény: 100%.
3. **Téves összevonás egy hibás csonkolt nézet miatt.** A levágott idézetet a felismerés törzsszövegként olvasta. Javítás: az entitás minden nézetével összevetünk; a kemény ellentmondást mindegyikkel vizsgáljuk.
4. **Szegmenstörés fel nem ismert idézet miatt.** Javítás: fordított tartalmazás teljes nézettel szemben.
5. **Elmaradt idő.** Az OCR a pipát szóköz nélkül olvasta az időhöz („9:21W”, „9:144”). Javítás: az időminta nem követel szóhatárt.
6. **Téves illesztés csonka lábléc miatt.** Egy 47 px-es szeleten az OCR „1:59”-et olvasott „9:35” helyett. Javítás: a felül csonkolt buborék nézetablak-szélen álló láblécét nem használjuk.
7. **Windows-zárolás (víruskereső/indexelő).** A véglegesítő átnevezés átmenetileg „hozzáférés megtagadva” hibát adott. Javítás: korlátos újrapróbálás minden atomikus átnevezésnél.
8. **Ékezetes útvonal (alpha telepítési teszt).** A Tesseract ANSI-ra alakítja az argumentumokat, így az „ő/ű” betűs nyelvi adatmappát nem találta. Javítás: a mappa munkakönyvtárként adódik át.
9. **Mérési hibák a benchmarkban:**
   - a memóriacsúcsba a videó generálása is beleszámított (2,8 GiB → valójában 159 MiB);
   - a nem annotált szélső szeletek hamis üzenetnek számítottak.

   Mindkettő javítva, és a módszertanban dokumentálva.
10. **Fejlesztői környezet és desktop:**
    - a WPF ideiglenes `*_wpftmp.csproj` projektjeit a VS Code C# Dev Kit betöltötte: a XAML már nem hivatkozik saját assembly-típusra, így ilyen fájl nem keletkezik;
    - a szótárak teljes pack URI-t kaptak;
    - a DPI- és a smoke teszt időzítésfüggetlen lett.

## M7 eredmények

Részletek: [docs/DESKTOP.md](docs/DESKTOP.md) (felület, IPC, tesztek), [docs/adr/0001-ipc.md](docs/adr/0001-ipc.md), arculat: [docs/BRANDING.md](docs/BRANDING.md).

- **IPC worker** (`fct_engine/ipc/`):
  - `python -m fct_engine worker`: JSON Lines a stdin/stdout-on, szigorú boríték;
  - verzióütközésnél leáll (3-as kód);
  - parancsok: ügy, lista, részletek, képkockák, keresés, export, ingest és feldolgozás háttérfeladatként, a 9 review művelet;
  - a háttérfeladat progress-szel fut és megszakítható; a worker heartbeatet küld;
  - a stderr-re chat szöveg nem kerül.
  - A feldolgozási lánc közös a CLI-vel (`fct_engine/process.py`).
- **C# megoldás** (`src/desktop/FCT.sln`):
  - NuGet csomag nélkül, hálózat nélkül fordul, figyelmeztetés = hiba, XML-dokumentáció kötelező.
  - `FCT.Core`: IPC kliens (shell nélküli indítás; kérés–válasz párosítás; összeomlás, lefagyás és verzióhiba felismerése), modellek, nézetmodellek.
  - `FCT.UI`: `FCT.exe` WPF, MVVM.
  - `FCT.Tests`: saját futtató.
- **Felület:**
  - bal oldalt ügy, bizonyítékok, feldolgozás és megszakítás, export;
  - középen a pontos képkocka a forrás-befoglalóval (görget a befoglalóhoz, szöveges forráscímkét is mutat), előző/következő képkocka, nagyítás, valamint a videó PTS szerinti (közelítő) pozicionálással;
  - jobb oldalt a szűrők (státusz, irány, szöveg ékezet nélkül is, dátum), a számlálók, előző/következő ellenőrizendő üzenet és az üzenetbuborékok.
- **Review szerkesztő:**
  - a nyers OCR mellett a szerkeszthető munkaváltozat;
  - feladó, idő és irány javítható, ismeretlennek jelölhető;
  - a mentés és a jóváhagyás külön lépés;
  - kizárás, az eredeti visszaállítása, előzmény;
  - kötegelt jóváhagyás előnézettel;
  - összevonás, szétválasztás, átsorolás, valamint hiányzó üzenet felvétele a képkockán húzott téglalappal.
- **Biztonsági és használhatósági viselkedés:**
  - mentetlen módosításnál megerősítés üzenetváltáskor és kilépéskor;
  - elavult revíziónál a friss állapot töltődik be, a saját szerkesztés megmarad;
  - a worker összeomlásakor hibasáv jelenik meg, a motor újraindítható.
- **Nyelv és téma:** HU (alapértelmezett) és EN, sötét és világos téma, futás közben váltható; induláskor az utolsó ügy újranyílik.
- **Arculat:** B1–B5 kész; B6 PerMonitorV2 manifesttel és rendertesztekkel, a valódi monitor-méretezés kézi ellenőrzése M8.

Elfogadási feltételek (plan.md M7):

| Feltétel | Eredmény |
| --- | --- |
| MVVM, subprocess, progress/cancel, videó, crop és review | Kész. |
| Teszt: IPC verzióhiba | ✔ mindkét irányban (worker → 3-as kód; kliens → leállítás) |
| Teszt: worker crash | ✔ a függő kérés hibával zárul, a Crashed esemény jelez, a felületen hibasáv |
| Teszt: megszakítás | ✔ valódi workeren futó feldolgozás, `cancelled` (130), utána a worker használható |
| Teszt: HU/EN | ✔ azonos kulcsok, teljes lefedés (XAML és nézetmodell), futás közbeni váltás a felületen is |
| Teszt: review revízió | ✔ valódi workeren és a nézetmodellben (a saját szerkesztés megmarad) |
| Elfogadás: valódi Windows smoke test, forrásra ugrás és újranyitás | ✔ UI Automation a valódi `FCT.exe`-vel és workerrel, feldolgozott szintetikus ügyön (lépései: docs/DESKTOP.md 5.); újranyitás után a javítás megmaradt; audit lánc ép |

### Fejlesztés közben talált és javított hibák

1. **Indítókép.** A linkelt `SplashScreen` build-elem nem találta az erőforrást, és az FCT.exe induláskor összeomlott. Ezt a smoke teszt mutatta ki. Javítás: az indítókép kódból, a beágyazott logóból jelenik meg.
2. **Olvashatóság (felhasználói visszajelzés).** Sötét témában a legördülő listák, menük és fülek világos alapján világos betű volt, a státuszjelvényeken pedig fehér betű sárga alapon.
   - Gyökérok: egy implicit szövegstílus, és az, hogy a rendszertéma a fül tartalmát feketére állítja.
   - Javítás: külön szövegszínek, saját kijelölésszín, WCAG AA kontrasztteszt mindkét témára, élő WPF-ellenőrzés.
3. **Rossz pack-URI.** A logóra mutató hivatkozás assembly nélküli volt, ezért más folyamatból (teszt) nem oldódott fel. Javítás: `FCT;component` forma.
4. **`.gitignore`.** Az általános `models/` szabály Windows alatt a `FCT.Core/Models` forráskódot is kizárta volna. Javítás: csak a gyökér `/models/` mappa kizárt.
5. **Smoke teszt.** A párbeszédablak-figyelő a teljes asztali UIA-fát bejárta, ezért túl lassú volt. Hiba esetén pedig nyitva hagyta az alkalmazást. Javítás: csak a folyamat saját ablakait figyeli, és mindig leállítja az alkalmazást.
6. **IPC boríték.** A spontán üzenetek (heartbeat, olvashatatlan sorra adott hiba) üres `request_id`-ját a parser elutasította. A szabály most explicit.

### Korlátok

- A worker helye fejlesztői elrendezésben (`.venv`) vagy `FCT_PYTHON`/`FCT_ENGINE_ROOT` alapján található meg; a telepítőcsomag az M8 feladata.
- A videó pozicionálása közelítő; a pontos forrás a PNG.
- A valódi Windows DPI-méretezés és a monitorváltás kézi ellenőrzése: M8.
- A felületet valódi vizsgálói munkafolyamaton még nem próbálták ki; a teljes, végponttól végpontig tartó validáció az M8 feladata.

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
| pytest | **426 sikeres, 4 kihagyva** (430 teszt, 2026-12-01, M10 után), 15 subteszt – FFmpeg-gel, Tesseracttal és a helyi MiniCPM-OCR modellel futtatva |
| ↳ M10 | `test_ai_m10.py` (33: loopback-szabály, proxy, átirányítás, méret- és időkorlát, gyanújelzések, adapter, javaslatok, átvétel/elutasítás, append-only, CLI, IPC); `test_m10_minicpm.py` (valódi modell: lenyomat, determinizmus, üres kivágás); `test_m8_offline.py` (ADR 0004 kivétel, a hagyományos lánc nem tölt be HTTP-klienst); desktop `AiSuggestionsAreOptInAndReviewed` |
| ↳ kihagyva | `test_symlink_rejected` (fejlesztői mód nélkül nem hozható létre link; a junctiont a `test_junction_parent_rejected` lefedi); `test_m4_paddle` (a PaddleOCR helyi környezete ebben a futásban nincs beállítva; M4-ben valódi környezetben sikeres); `test_viber_source_crop_contains_time[whatsapp]` (csak Viberre értelmes); `test_foreign_ui_is_unsupported[tapetas_chat-whatsapp]` (chatfelület mintás háttérrel, indoklás a tesztben) |
| ↳ M9 | `test_layout_m9.py` (58: 2×48 képernyős mátrix, soron belüli / külső lábléc, dátum-pirula, rövid buborék, idegen felület, profilok); `test_m9_units.py` (42: kisimítás, dátum, idő, illesztés, maszkolás); `test_m9_messengers.py` (teljes lánc WhatsApp- és Viber-felvételen); e2e benchmark 2×30 videó + Signal-regresszió |
| ↳ M8 | `test_m8_offline.py` (2), `test_m8_unicode_paths.py` (2), regressziós tesztek a benchmark hibáira (layout 4, illesztés 3, tárolás 1); e2e benchmark 30 videó; release gate |
| ↳ M7 (Python) | `test_ipc_worker.py` (5): verzióhiba, hibás üzenet, lekérdezések és review IPC-n, háttérfeladat és megszakítás, heartbeat |
| ↳ M6 | `test_review.py` (12), `test_export.py` (10), `test_m6_end_to_end.py` (teljes CLI-lánc) |
| ↳ M5 | `test_reconstruction_align.py` (12 eset), `test_m5_reconstruction.py` (teljes lánc arany mintán), `test_layout_signal.py::test_narrow_bubble_footer_separated` (8 eset) |
| ↳ M4 egységtesztek | `test_ocr_units.py`, `test_paddle_units.py`: CER/WER, NFC, kategóriák, előfeldolgozás, profil-pin, Paddle modellfájl-hash és hibás/hiányzó fájl |
| ↳ M4 integráció | Tesseract valódi motoros tesztek; `test_m4_paddle.py` valódi PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 környezetben, helyi modellekkel |
| ruff (D, S, BLE) | hibátlan (src, tests, benchmark) |
| mypy (strict) | hibátlan, 66 forrásfájl |
| dotnet build | hibátlan, figyelmeztetés nélkül (`-warnaserror`), hálózat nélkül |
| desktop tesztek | **24 / 24 sikeres**: IPC 6, nézetmodell 8, erőforrás 5, kontraszt 2, DPI 1, UI Automation smoke 1 |
| OCR-benchmark | Tesseract: 1800 × 5 változat; PaddleOCR: 1800 × `gray_norm` (1793 s); 120 mintás közvetlen részhalmaz is. |

Dokumentáltság: minden új modul magyar fejléccel, minden függvény/osztály/teszt magyar docstringgel; az SQL migrációk kommentezve; a profilok leírva (`profiles/*/README.md`); `docs/OCR.md`, `docs/RECONSTRUCTION.md` (példák és határesetek), `docs/REVIEW.md`, `docs/EXPORT.md`; a JSON-szerződések `$comment` leírással (`contracts/`).

## Ismert korlátok és kockázatok

- **Valódi felvételen nem validált** sem a layout, sem az OCR: valódi Signal-felvételen eddig csak egy rövid részleten volt hibakeresés, mért pontosság nincs. Az OCR-mérés Windows-betűkkel készült; az Android Roboto betűje nem volt mérhető.
- A Windows OCR kizárva (nincs magyar nyelv). A PaddleOCR profil-pinjei (det/rec) opcionálisak, nincsenek beállítva.
- Rekonstrukció (M5): lásd fent, „Korlátok”.
- Több előfeldolgozási változatnál a bizonyosság-alapú választás üres régiónál a kitalált szöveget részesítheti előnyben – ezért alapértelmezés az egyetlen `gray_norm`.
- Emojit tartalmazó feladónévnél az emoji nem jelölt; generikus profilban nincs OCR-régió.
- Layout (M3): tapéta, színátmenetes buborék, fekvő tájolás, kijelzőfotó nem támogatott; 10 dp alatti szelet, 18 dp alatti csatolmány-csík, levágott avatar nem jelölt; automatikus profilfelismerés nincs.
- Korábbi mérföldkövekből: ACL, audit lánc vége, dekódolási limitek, licencek (FFmpeg GPL build, PyAV beépített FFmpeg) – nyitott, dokumentált.

## Következő lépés

1. Pontosság mérése valódi felvételen: kézzel ellenőrzött referencia-átirat egy részleten, majd a teljes felvétel újrafuttatása.
2. A sikertelen görgetésmérések és a `test_m5_reconstruction` hibájának kivizsgálása.
3. Bináris kiadás előtt (docs/RELEASE.md): csomag újraépítése, release gate, `THIRD_PARTY` kiegészítése, tiszta VM-es próba, DPI-ellenőrzés, névellenőrzés (docs/NAMING.md).
4. Magyar finomhangolt modell (MiniCPM-OCR-HUN) elkészülte után az AI-mérés megismétlése (`benchmark/run_ai_benchmark.py`).
