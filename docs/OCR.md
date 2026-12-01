# OCR (M4): hagyományos OCR, Tesseract baseline

Állapot: M4, 2026-11-29. Forrás: plan.md 6.4, 9. (M4), 10. és 14. szakasz. Kód: `src/engine/fct_engine/ocr/`, benchmark: `benchmark/run_ocr_benchmark.py`, jelentés: [benchmark/reports/ocr-2026-11-29.md](../benchmark/reports/ocr-2026-11-29.md).

> **Korlát:** minden mérés **szintetikus** mintán készült, Windows rendszerbetűkkel (az Android Roboto betűje nincs a gépen), illetve szintetikus Signal-szerű felvételen. Valódi felvételen a pontosság eltérhet (M8). Generatív AI (MiniCPM, Ollama) az M10 AI kapuig nem használható, és nincs is bekötve.

## 1. Felépítés

- **Semleges interfész** (`ocr/engine.py`): `OcrEngine.recognize(image, languages, config) -> OcrResult`. Az eredmény: szöveg, szavankénti befoglaló és bizonyosság, motor/verzió/modell-lenyomat, futásidő. A bizonyosság motorspecifikus és kalibrálatlan.
- **Tesseract-adapter** (`ocr/tesseract.py`): 5.5.3, LSTM (`--oem 1`), `hun+eng`. A kép PNG-ként a stdin-en megy be, shell nélkül, 60 s időkorláttal, egy szálon.
  - A szavankénti kimenet a `-c tessedit_create_tsv=1` kapcsolóval érkezik. A `tsv` konfigurációs fájlnevet egyedi `--tessdata-dir` mellett a Tesseract nem találja, és **csendben** sima szöveget ad (mért hiba).
  - **Modell-integritás:** a `hun`/`eng` modellek SHA-256 lenyomata minden kísérlethez rögzül. A profil rögzíti az elvárt lenyomatot; eltérésnél a feladat el sem indul.
  - **Csendes nyelvkiesés elleni védelem:** sérült (csonkolt) `hun` modellnél a Tesseract a magyart kihagyja, angollal fut tovább, és 0-s kóddal lép ki (mért viselkedés). A hibakimenetet figyeljük, és ezt strukturált hibává alakítjuk.
- **Előfeldolgozás** (`ocr/preprocess.py`): az eredeti kivágás változatlan. A származtatott változatok determinisztikusak; a paramétereik és a PNG-lenyomatuk a kísérlettel együtt rögzül, így újra előállíthatók és ellenőrizhetők.
  - `gray_norm`: szürkeárnyalat → polaritás-normalizálás (sötét szöveg világos alapon; a kék buborék fehér szövegénél invertál) → kontrasztnyújtás → háttérszínű keret.
  - `gray_norm_up2`, `clahe_up2`, `otsu_up2`: ugyanez nagyítással, CLAHE-vel, illetve binarizálással (összehasonlításra).
- **Piktogram (emoji) kezelés:** a nem-eredeti változatok előtt a telített, sűrű, kitöltés–szöveg színszakaszon kívüli foltokat letakarjuk, és **piktogramként, befoglalóval jelöljük**. A motor így nem talál ki karaktert helyettük (plan.md 6.4).
  - A **feladócímkénél nincs maszkolás**, mert Signalban az színes szöveg. A félkövér színes betűk sűrűsége (0,34–0,6) átfed a tömörített emojiéval, így sűrűség alapján nem választhatók szét.
- **PaddleOCR-adapter** (`ocr/paddle_engine.py`, `ocr/paddle_worker.py`): 3.7.0 / PaddlePaddle 3.3.1, CPU, elkülönített `.venv-paddle`; a Tesseracttal azonos `OcrEngine` szerződés. Tartós, JSON Lines workerrel fut, a párhuzamos hívásokat sorosítja. A `PP-OCRv6_medium_det` és `PP-OCRv6_medium_rec` modelleket csak a megadott helyi mappából használja; az automatikus modellforrás-ellenőrzés tiltva, HTTP(S) proxy egy elérhetetlen helyi címre állítva. Letöltést a futás nem végez.
  - A detektáló és felismerő modell szerepenkénti hash-e a `inference.pdiparams`, `inference.json` és `inference.yml` SHA-256 értékeiből képzett SHA-256; a profil `model_sha256.det` / `.rec` kulccsal rögzítheti.
  - A soronkénti felismerést a közös `OcrWord` sorrekordként tárolja; a motor saját, nem kalibrált pontszáma nem vethető össze a Tesseract bizonyosságával. A `languages`, PSM és OEM csak közös kéréshivatkozás, a tényleges nyelvi képességet a modell határozza meg.
  - A worker külön folyamatban tartja a Paddle függőségeit, a diagnosztikát stderr-re írja, a protokoll stdouton marad. A memóriaadat a worker és alfolyamatainak Windows `peak_wset` értékeit összegzi; ez külön folyamatok csúcsainak összege, nem pillanatnyi közös RSS.
- **Mérés** (`ocr/metrics.py`): CER/WER Unicode NFC-vel, nyers és normalizált (gondolatjel, idézőjel, szóköz) összevetés külön. Hibakategóriák: ékezet, kis-/nagybetű, szám, írásjel, betű, kihagyás, betoldás, kitalált szöveg. Ékezet-pontosság. Minden számláló és nevező.
- **OCR-feladat** (`ocr/pipeline.py`):
  - régiók: a layout buborék-alrégiói (törzs = a szövegsorok uniója, feladó, lábléc, idézet);
  - minden kísérlet megmarad (`ocr_attempts`, append-only, `0004` migráció), a kiválasztott jelölt;
  - a szódobozok és piktogramok a **képkocka** koordinátáiban tárolódnak;
  - review-jelzések: `empty`, `low_confidence`, `uncertain_words`, `pictographs`, `engine_error`;
  - 2 worker, 32-es korlátos sor; a képkocka-PNG hash-ét használat előtt ellenőrzi.

## 2. Összevetés (benchmark)

1800 szintetikus minta: 5 betűtípus (Segoe UI, Arial, Calibri, Tahoma, Verdana) × 3 méret (22/30/40 px) × 3 buborékstílus (világos bejövő, kék kimenő, sötét bejövő) × tömörítetlen / tömörítés-szerű romlás (4:2:0, elmosás, JPEG 70). Kategóriák: ékezetes, szám, dátum/idő, vegyes HU/EN, többsoros, emoji, csak-emoji, üres. Teljes jelentés (csoportonként, hibakategóriánként): [benchmark/reports/ocr-2026-11-29.md](../benchmark/reports/ocr-2026-11-29.md).

| Változat | CER (nyers) | CER (normalizált) | WER | Ékezet helyes | Pontos egyezés | Üres/csak-emoji → kitalált szöveg | Átl. idő |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `original` | 9,54% (4215/44190) | 9,34% | 11,94% | 5469/6030 | 1346/1800 | 5/180 | 220 ms |
| **`gray_norm`** | **0,40% (175/44190)** | **0,19%** | **1,90%** | **6015/6030** | **1657/1800** | **0/180** | 206 ms |
| `gray_norm_up2` | 0,70% | 0,50% | 2,66% | 5898/6030 | 1591/1800 | 5/180 | 216 ms |
| `clahe_up2` | 0,71% | 0,51% | 2,74% | 5912/6030 | 1592/1800 | 5/180 | 216 ms |
| `otsu_up2` | 0,97% | 0,76% | 3,00% | 5785/6030 | 1572/1800 | 5/180 | 212 ms |

Tesseract csúcs-munkakészlet egy futás alatt: 44,7 MiB. Motor: 5.5.3.20260724; modellek: `hun` 35067e7c…, `eng` 7d4322bd… (`tessdata_fast`).

**Hibakategóriák a `gray_norm`-nál** (karakterszint): írásjel 94 (főleg a gondolatjel `–` → `-`; normalizálva eltűnik), szám 32, betoldás 27, ékezet 13, betű 4, kihagyás 4, kis-/nagybetű 1, **kitalált szöveg 0**.

**Következtetések:**

- Az előfeldolgozás nélküli (`original`) Tesseract a kék kimenő buborék fehér szövegén szinte használhatatlan (CER 26%, a karakterek nagy része kimarad). A polaritás-normalizálás ezt 0,46%-ra javítja.
- A 2× nagyítás összességében **ront**, a 40 px-es szövegen különösen (1,28%). Csak-emoji buborékra szöveget talál ki.
- **Alapértelmezés: egyetlen `gray_norm` változat.**
  - Több változatnál a kiválasztás a legnagyobb átlagos bizonyosságot választja. Az üres eredménynek nincs bizonyossága, ezért egy kitalált, de bizonyossággal rendelkező eredmény nyerne.
  - Ez a kockázat a jelenlegi kiválasztási szabálynál fennáll; több változat csak tudatosan, a profilban állítható be.

### PaddleOCR/Tesseract közvetlen részhalmaz-összevetés

Mindkét motor ugyanazt a kicsinyített, 120 mintás szintetikus készletet és a
`gray_norm` változatot kapta; így a motorok közti különbség azonos mintán
látható. A részletes, nyers kimenetek: [PaddleOCR](../benchmark/reports/comparison-small/ocr-2026-11-29-paddleocr-small.md) és
[Tesseract](../benchmark/reports/comparison-small/ocr-2026-11-29-small.md).

| Mérőszám | PaddleOCR 3.7.0 | Tesseract 5.5.3 |
| --- | ---: | ---: |
| Minták | 120 | 120 |
| CER (nyers) | 1,93% (57/2946) | 0,68% (20/2946) |
| WER | 11,05% | 2,71% |
| Ékezetes karakter helyes | 363/402 | 402/402 |
| Pontos egyezés | 93/120 | 106/120 |
| Üres/csak-emoji mintán kitalált szöveg | 0/12 | 0/12 |
| Átlagos felismerési idő | 856,4 ms | 208,4 ms |
| Csúcs-munkakészlet | 500,7 MiB | 44,6 MiB |

A kis mintán is a Tesseract baseline volt jobb; a teljes mérés ezt megerősíti (lent).

### PaddleOCR/Tesseract teljes összevetés (1800 minta, `gray_norm`)

Azonos 1800 mintás készlet, azonos `gray_norm` bemenet. Jelentések: [PaddleOCR](../benchmark/reports/ocr-2026-11-29-paddleocr.md), [Tesseract](../benchmark/reports/ocr-2026-11-29.md).

| Mérőszám | PaddleOCR 3.7.0 (PP-OCRv6 medium) | Tesseract 5.5.3 (tessdata_fast) |
| --- | ---: | ---: |
| CER (nyers) | 1,90% (839/44190) | **0,40% (175/44190)** |
| WER | 10,80% | **1,90%** |
| Ékezetes betű helyes | 5464/6030 (90,6%) | **6015/6030 (99,75%)** |
| Pontos egyezés | 1389/1800 | **1657/1800** |
| Üres/csak-emoji → kitalált szöveg | 0/180 | 0/180 |
| Átlagos idő / minta | 989 ms | **206 ms** |
| Csúcs-munkakészlet | 550,7 MiB | **44,7 MiB** |

Kategóriánként (CER, PaddleOCR / Tesseract):

| Kategória | PaddleOCR | Tesseract |
| --- | ---: | ---: |
| ékezetes | 3,71% | 0,10% |
| dátum/idő | 5,12% | 0,02% |
| szám | **0,00%** | 0,72% |
| vegyes HU/EN | **0,06%** | 2,03% |
| többsoros | 0,10% | 0,02% |
| emoji (szöveg) | 0,00% | 0,59% |

**Következtetés:**

- A PaddleOCR **hibamintázata eltér**: a számokat, a vegyes sorokat és a gondolatjelet jobban olvassa.
- Magyar ékezetekben viszont **lényegesen gyengébb** (296 ékezethiba: ő/ű → ó/ú/ü jellegű tévesztések, és 489 kihagyás).
- 4,8-szor lassabb, és 12-szer több memóriát használ.
- **A profil alapértelmezése Tesseract marad.** A PaddleOCR választható, másodlagos motor (`--ocr-engine paddleocr`), nem automatikus tartalék.
- A két motor eredményének összevetése az M5 review-sorhoz javaslatként felhasználható, de egyik sem írhatja felül a másikat (plan.md 14.).

### Végponttól végpontig

Magyar, TrueType-betűs, csoportos, szintetikus Signal-szerű felvétel (1080 × 2400, x264): képkocka → layout → OCR, a nem csonkolt buborékokon a ground truth-hoz mérve.

| Régió | Pontos egyezés | CER | Ékezet helyes |
| --- | --- | --- | --- |
| Törzs | 9/9 | 0% (0/284) | 64/64 |
| Lábléc (idő) | 9/9 | 0% | – |
| Feladócímke | 5/5 | 0% | – |

## 3. Motorok állapota

| Motor | Állapot |
| --- | --- |
| Tesseract | Használatban (baseline). |
| PaddleOCR | M4-ben integrálva és valódi modellen próbálva, külön `.venv-paddle` környezetben (3.7.0 / 3.3.1). A det/rec modellek helyiek, hash-ellenőrzöttek, futáskor automatikus letöltés nincs. Az 1800 mintás teljes készleten összevetve (lásd fent). |
| Windows OCR | Kizárva: a gépen csak `en-US` felismerő van, a magyar támogatás nem igazolható. |
| MiniCPM-OCR | M10: csak elkülönített AI-javaslat, nem OCR-motor a feldolgozásban (docs/AI.md). |

## 4. Elfogadási feltételek (plan.md M4)

| Feltétel | Eredmény |
| --- | --- |
| Motorverziók és hash-ek | Minden kísérletnél rögzítve (motor, verzió, modell-lenyomatok, beállítás, előfeldolgozás és a származtatott kép lenyomata); a profil rögzíti az elvárt modell-lenyomatot. |
| HU ékezetes minták | Benchmark: 6015/6030 ékezetes betű helyes (99,75%); végponttól végpontig 64/64. |
| Offline futás | A Tesseract helyi program, helyi nyelvi adattal; a motor nem használ hálózatot, és a kód sem nyit kapcsolatot. Hálózat nélküli gépen végzett ellenőrzés: M8 (`verify-offline`). |
| Hibás modell kezelése | Hiányzó nyelv (`ocr_language_missing`), sérült modell (`ocr_engine_failed`, csendes nyelvkiesés felismerve), eltérő lenyomat (`ocr_model_hash_mismatch`) – mind valódi Tesseracttal tesztelve. |
| Mock nem helyettesíti a valós tesztet | Az integrációs tesztek valódi Tesseracttal futnak; mock nincs. |
| PaddleOCR összehasonlítás | **Kész:** 1800 mintán, azonos `gray_norm` bemeneten. Tesseract CER 0,40%, ékezet 99,75%; PaddleOCR CER 1,90%, ékezet 90,6%, de a számokban jobb. |

## 5. Ismert korlátok

- Szintetikus validáció (lásd fent); az Android betű (Roboto) nem volt mérhető.
- Emojit tartalmazó feladónévnél az emoji nem jelölt (a feladócímkén nincs maszkolás).
- Generikus profilban (nincs buborék) nincs OCR-régió; a teljes képes OCR későbbi bővítés.
- A CER a gondolatjel- és idézőjelváltozatok miatt nyersen magasabb; a normalizált érték külön szerepel.
- Csonkolt buborék szövegét az OCR felismeri, de a hiányzó részt nem pótolja (helyesen); a darabok összefűzése az M5 feladata.
