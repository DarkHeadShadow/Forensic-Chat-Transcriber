# Export (M6)

Ez a dokumentum a munkaváltozat kiadását írja le: formátumok, változatok, forráshivatkozások, biztonság és manifest. Követelmények: plan.md 8. és 15. szakasz; arculat: docs/BRANDING.md, B7.

Kód: `src/engine/fct_engine/export/` (`snapshot.py`, `writers.py`, `branding.py`, `service.py`). Szerződések: [contracts/export.schema.json](../contracts/export.schema.json), [contracts/export-manifest.schema.json](../contracts/export-manifest.schema.json).

> Az export a feldolgozás és a kézi review aktuális eredménye; **nem automatikusan hiteles jegyzőkönyv**. Ez a figyelmeztetés minden formátumban és a manifestben is szerepel.

## 1. Használat

```powershell
python -m fct_engine export --case-dir D:\FCT-Cases\Demo --format json --output D:\FCT-Cases\Demo\exports\demo.json
python -m fct_engine export --case-dir D:\FCT-Cases\Demo --format html --variant approved
python -m fct_engine verify-export --manifest D:\FCT-Cases\Demo\exports\demo.json.manifest.json --case-dir D:\FCT-Cases\Demo
```

| Kapcsoló | Jelentés |
| --- | --- |
| `--format` | `json`, `csv`, `txt`, `html` |
| `--variant` | `current` (alapértelmezés), `raw`, `approved`, `comparison` |
| `--output` | Kimeneti fájl. Hiányában `<ügy>/exports/<UTC idő>_<változat>.<kit>`. |
| `--evidence-id` | Csak a megadott bizonyíték (ismételhető). |
| `--include-excluded` | A kizárt üzenetek is bekerülnek, kizártként jelölve. |
| `--with-history` | A review-előzmények külön fájlba kerülnek (`<név>.history.json`, CSV-nél `.history.csv`). |
| `--csv-bom` | UTF-8 BOM a CSV elején (Excel). |

**Kilépési kódok:**

| Kód | Jelentés |
| --- | --- |
| 0 | Sikeres export. |
| 5 | Részleges export; a fájlok elkészültek, lásd a 3. pontot. |
| 3 | Létező kimenet, INVALID bizonyíték, módosult forrásfájl vagy sérült export (`verify-export`). |

## 2. Változatok

| Változat | Tartalom | Mi marad ki (a manifest megszámolja) |
| --- | --- | --- |
| `current` | A munkaváltozat: javított szöveg, ennek hiányában OCR; minden üzenet a státuszával. | Kizártak (kérésre bekerülnek) |
| `raw` | Nyers OCR: a review előtti mezőértékek és az eredeti sorrend. | Kézi és szétválasztott üzenetek |
| `approved` | Csak a `verified` és `corrected` üzenetek. | Minden más, státuszonként; az export **részleges** |
| `comparison` | A munkaváltozat és mellette a nyers érték (`raw`), a változott mezők listájával (`changed_fields`). | Kizártak (kérésre bekerülnek) |

A nem ellenőrzött üzenet sehol nem jelenik meg hitelesítettként:
- minden rekordban szerepel a `review_status`, a magyar `status_label` és a `verified` logikai mező;
- a HTML és a TXT szövegesen és ikonnal is jelöli a státuszt.

## 3. Részleges export

Az `is_partial` értéke igaz, és a `partial_reasons` megadja az okot, ha:

| Ok | Jelentés |
| --- | --- |
| `no_reconstruction:<id>` | A bizonyíték nincs feldolgozva. |
| `coverage_gap:<id>` | A képkocka-kiválasztás lefedetlen szakaszt (gap) jelzett. |
| `variant_filter:approved_only` | Csak a jóváhagyott üzenetek szerepelnek. |

Ilyenkor a HTML és a TXT fejlécében feltűnő figyelmeztetés jelenik meg, a JSON-ban és a manifestben mező jelzi, a CLI pedig 5-ös kóddal lép ki. A szegmenshatár (`segment_break`) a `gaps` listában szerepel, de önmagában nem tesz részlegessé.

## 4. Forráshivatkozás üzenetenként

Minden üzenet `sources` listája tartalmazza a saját forrásokat, valamint (`relation: merged:<id>`) az összevonással beolvasztott üzenetekéit is. Forrásonként:

| Adat | Mezők |
| --- | --- |
| Azonosítás | observation, szerep (`primary` / `partial` / `repeat_view`) |
| Bizonyíték | azonosító és SHA-256 |
| Képkocka | azonosító, dekódolási sorszám, PTS és `time_base`, videópozíció (µs) |
| Elhelyezés | bbox |
| Kivágás | ügyön belüli útvonal, SHA-256 és relatív link az exportfájl mappájából |
| Teljes képkocka-PNG | ugyanígy: útvonal, SHA-256, relatív link |
| Felismerés | layout-profil és -verzió; az OCR motor, verzió, modell-lenyomat és előfeldolgozás |

A relatív link eltérő meghajtón `null`; ilyenkor az ügyön belüli útvonal használható.

A `pipeline` lista a felhasznált feladatokat adja (képkocka, layout, OCR, rekonstrukció), konfiguráció- és modell-lenyomattal együtt.

## 5. Integritás

- **INVALID** bizonyíték nem exportálható (`evidence_invalid`).
- Minden hivatkozott kivágás és képkocka hash-ét újraszámoljuk. Hiány vagy eltérés esetén az export megtagadva (`crop_tampered`, `frame_missing` …): hamis forráslinket nem adunk ki.
- A pillanatkép egy olvasási tranzakcióban készül (SQLite WAL), így konzisztens.

## 6. Biztonság

**Felülírás.**
- Ha bármelyik kimeneti fájl (export, előzmény, manifest) létezik, az export megtagadva (`export_exists`).
- A fájlok kizárólagos létrehozással (`xb`) készülnek.
- A célmappa és szülői nem lehetnek linkek vagy junctionök.

**HTML.**
- Minden adatból származó szöveg escape-elt, attribútumban is.
- Nincs külső JS, CSS, betűtípus vagy CDN.
- A `Content-Security-Policy` beállítása `default-src 'none'`. Csak a beágyazott stílus és a data URI kép (logó) engedélyezett. A szkript eleve tiltott.
- A forráslinkek csak általunk számolt, séma nélküli relatív útvonalak.

**CSV.**
- Formula injection elleni védelem: a `=`, `+`, `-`, `@`, tabulátor vagy kocsivissza kezdetű cella elé `'` kerül. Így a táblázatkezelő nem képletként értelmezi.
- A nyers érték a JSON exportban változatlan.
- A negatív számok (pl. `-5`) is `'`-t kapnak. Ez szándékos: a védelem nem tesz különbséget.
- Sorvég `CRLF`. A források oszlop formátuma: `frame_id|pts|video_position_us|x,y,w,h|crop_relpath|crop_sha256|role`; több forrás `;`-vel elválasztva.

**Napló.** Az audit eseménybe (`export`) chat tartalom nem kerül, csak:
- a formátum és a változat;
- a darabszámok;
- a fájlok neve és hash-e;
- a manifest lenyomata.

## 7. Manifest és ellenőrzés

Az export mellett `<kimenet>.manifest.json` készül (`fct.export_manifest/1`). Tartalma:
- a fájlok neve, szerepe, mérete és SHA-256 lenyomata;
- az export azonosítója, ideje, készítője és beállításai;
- a darabszámok státuszonként, valamint a kihagyások;
- a részlegesség okai;
- a bizonyítékok lenyomatai;
- a feladatok.

A manifest készül utoljára. Ha egy exportfájl mellől hiányzik a manifest, az befejezetlen exportot jelez.

A manifest saját SHA-256 lenyomata az ügy `exports` táblájába és az audit naplóba kerül.

A `verify-export` két módban fut:

| Mód | Mit ellenőriz |
| --- | --- |
| Ügy nélkül (a címzettnél) | A fájlokat a manifest szerint. Csak egyszerű, a manifest melletti fájlnév fogadható el (útvonal-bejárás ellen). |
| `--case-dir` megadásával | Ezen felül a manifest lenyomatát az ügy naplójával is összeveti. Így leleplezhető, ha valaki a fájl módosítása után a manifestben a hash-t is átírta. |

## 8. Arculat (B7)

A HTML fejlécében a jóváhagyott logó (`assets/logos/FCT-logo-600.png`) beágyazva, data URI-ként jelenik meg:
- Beágyazás előtt a program ellenőrzi az `assets/SHA256SUMS` szerinti lenyomatot. Módosított logó esetén az export megtagadva (`branding_asset_modified`).
- A fejléc a sötét alapszínt (`#031426`) használja. A logó világos panelen jelenik meg, mert sötét háttéren a felirata nem olvasható (B4 elve).
- A státuszszínek a jóváhagyott palettából származnak, mindig szöveges címkével és ikonnal együtt.
- Az arculati mappa helye felülírható az `FCT_ASSETS_DIR` környezeti változóval.

## 9. Korlátok

- A pillanatkép a memóriában épül fel; ez néhány ezer üzenetes ügynél nem gond.
- A HTML a kivágásokra linkkel hivatkozik, nem ágyazza be őket. A link az ügymappa szerkezetétől függ, ha az export az ügyön kívülre kerül.
- PDF, DOCX és XLSX később készül (plan.md 8.: M9 után).
