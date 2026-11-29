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
| PaddleOCR | **Jóváhagyásra vár:** csomag és modellek letöltése szükséges; a modell-letöltés automatikus módját ki kell kapcsolni, és a modelleket hash-sel, offline kell biztosítani. Python 3.13-hoz elérhető (3.7.0 / paddlepaddle 3.3.1). |
| Windows OCR | Kizárva: a gépen csak `en-US` felismerő van, a magyar támogatás nem igazolható. |
| MiniCPM-OCR-HUN | Tilos az M10 AI kapuig. |

## 4. Elfogadási feltételek (plan.md M4)

| Feltétel | Eredmény |
| --- | --- |
| Motorverziók és hash-ek | Minden kísérletnél rögzítve (motor, verzió, modell-lenyomatok, beállítás, előfeldolgozás és a származtatott kép lenyomata); a profil rögzíti az elvárt modell-lenyomatot. |
| HU ékezetes minták | Benchmark: 6015/6030 ékezetes betű helyes (99,75%); végponttól végpontig 64/64. |
| Offline futás | A Tesseract helyi program, helyi nyelvi adattal; a motor nem használ hálózatot, és a kód sem nyit kapcsolatot. Hálózat nélküli gépen végzett ellenőrzés: M8 (`verify-offline`). |
| Hibás modell kezelése | Hiányzó nyelv (`ocr_language_missing`), sérült modell (`ocr_engine_failed`, csendes nyelvkiesés felismerve), eltérő lenyomat (`ocr_model_hash_mismatch`) – mind valódi Tesseracttal tesztelve. |
| Mock nem helyettesíti a valós tesztet | Az integrációs tesztek valódi Tesseracttal futnak; mock nincs. |

## 5. Ismert korlátok

- Szintetikus validáció (lásd fent); az Android betű (Roboto) nem volt mérhető.
- Emojit tartalmazó feladónévnél az emoji nem jelölt (a feladócímkén nincs maszkolás).
- Generikus profilban (nincs buborék) nincs OCR-régió; a teljes képes OCR későbbi bővítés.
- A CER a gondolatjel- és idézőjelváltozatok miatt nyersen magasabb; a normalizált érték külön szerepel.
- Csonkolt buborék szövegét az OCR felismeri, de a hiányzó részt nem pótolja (helyesen); a darabok összefűzése az M5 feladata.
