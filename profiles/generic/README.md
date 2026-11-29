# `generic` profil

Ismeretlen vagy még nem támogatott felülethez készült alapprofil. A JSON nem enged kommentet, ezért a mezők leírása itt van (plan.md 13. szakasz). A küszöbök **nem végleges konstansok**: M2-ben szintetikus tesztvideókon kalibráltuk őket, az M8 benchmark valós felvételein újra kell hangolni (plan.md 6.2).

## `selection` – képkocka-kiválasztás

A különbségek 0–1 skálán értendők: 0 = azonos, 1 = maximális eltérés, szürkeárnyalatos bélyegképen mérve.

| Kulcs | Jelentés | Kalibrációs megjegyzés |
| --- | --- | --- |
| `thumb_width` | A bélyegkép szélessége (px), amelyen a mozgás és változás mérése történik. | Kicsi, hogy minden dekódolt képkockára olcsó legyen. |
| `sharpness_width` | Az élességmérés egységes szélessége (px). | Ettől lesz a `min_sharpness` felbontásfüggetlen. |
| `min_sharpness` | A Laplace-variancia alsó határa; alatta a képkocka homályos, nem választható ki. | Szintetikus éles chatkép ≫ 60; erős elmosás (σ ≥ 4) < 60. |
| `motion_threshold` | Ennél nagyobb különbség az előző képkockához képest „mozgó” (görgetett) állapotot jelent. | A tömörítési zaj álló képen ≪ 0,004. |
| `min_shift_px` | A mozgáshoz szükséges legkisebb, hitelesen mért elmozdulás (bélyegkép-pixel). Elmozdulás nélküli változás (helyi animáció, gépelésjelző) tartalomváltozásnak számít. | 2 px/képkocka görgetés 640 px magas képen ≈ 0,5 bélyegkép-px. |
| `cut_threshold` | Ekkora hirtelen különbség, ha eltolással nem magyarázható, vágást vagy felületváltást jelent. | |
| `cut_hist_correlation` | Szakadásnál a két kép világosság-hisztogramjának korrelációja: ez alatt valódi vágás (nincs gap), felette túl gyors görgetés ugyanazon a felületen (gap). | Világos ↔ sötét téma: erősen negatív; ugyanaz a chat: ≈ 1. |
| `target_overlap` | Görgetés közben akkor választunk újat, ha az utolsó kiválasztottal közös rész erre csökkent. | 0,5: a szomszédos kiválasztások kb. félig fedik egymást. |
| `min_overlap` | Ennél kisebb átfedés két egymást követő kiválasztott képkocka között lefedettségi hiányt (gap) jelent. | Kisebb kell legyen, mint a `target_overlap`. |
| `max_residual` | Az eltolással illesztett képek megengedett maradék különbsége; fölötte az eltolásbecslés nem hiteles. | |
| `content_change_threshold` | Nyugalmi állapotban ekkora változás új információ (pl. új üzenet). | |
| `local_cell` | A helyi változásmérés cellamérete (bélyegkép-pixel). | 8 px ≈ 18 px a 360 px széles képen. |
| `local_change_threshold` | A legjobban megváltozott cella átlagos különbsége, amely fölött helyi új információt feltételezünk (reakció, időbélyeg, kézbesítési jelzés). A teljes képre átlagolt különbség ezekre vak. | x264 mérés: tömörítési zaj ≤ 0,0054 (CRF 28), időbélyeg ≈ 0,077, reakció ≈ 0,21. |
| `settle_min_change` | Görgetés megállásakor ennél nagyobb változásnál a megállt képet kiválasztjuk. | |
| `static_min_interval_ms` | Nyugalmi állapotban két kiválasztás közti minimális idő. | 500 ms = legfeljebb 2 kép/s (plan.md 6.2). |
| `roi_top_frac`, `roi_bottom_frac` | A vizsgálati sáv (ROI) felett / alatt kihagyott rész aránya; a nem görgő fejléc és beviteli sáv nélkül az átfedés a görgő területhez mérhető (plan.md 6.2). | Generikus: 0 (ismeretlen felület). Signal: 0,125 / 0,1. |
| `truncation_tolerance_ms` | Ha az utolsó képkocka ennél korábban van a konténer szerinti végnél, a stream csonkoltnak minősül. | |

A betöltő szigorú: ismeretlen kulcs hibát okoz, hogy egy elgépelt küszöbnév ne maradjon csendben hatástalan. A konfiguráció SHA-256 lenyomata a feldolgozási feladat idempotencia-kulcsának része, és bekerül az audit naplóba.

## `ocr`

| Kulcs | Érték | Jelentés |
| --- | --- | --- |
| `engine` | `tesseract` | Alapértelmezett OCR-motor. A `paddleocr` összehasonlító motor is választható külön környezettel; a `--ocr-engine` felülírhatja a profilértéket. |
| `languages` | `hun+eng` | Tesseract nyelvei (a CLI `--lang hun,eng` felülírhatja). PaddleOCR-nál ez csak a kérés metaadata: a nyelvi képességet a kiválasztott helyi modell határozza meg. |
| `variants` | `gray_norm` | Régiónként futtatott előfeldolgozási változat(ok). A benchmark (`benchmark/reports/ocr-2026-11-29.md`) alapján egyetlen `gray_norm`: CER 0,40%, kitalált szöveg 0/180. Több változatnál a nagyobb átlagos bizonyosságú nyer – üres régiónál ez a kitalált szöveget részesítheti előnyben, ezért nem alapértelmezett. |
| `psm` | törzs 6, feladó 7, lábléc 7, idézet 6 | Tesseract oldalszegmentálás régiófajtánként (6 = szövegblokk, 7 = egy sor), a plan.md 14. szakasza szerint profilban rögzítve. PaddleOCR-nál nem alkalmazott. |
| `oem` | 1 | Tesseractnál csak LSTM motor; PaddleOCR-nál nem alkalmazott. |
| `min_confidence` | 60 | Ez alatti átlagos bizonyosságnál `low_confidence` jelzés (review). |
| `uncertain_word_confidence` | 50 | Ez alatti szóbizonyosságnál a szó bizonytalan (`uncertain_words`). |
| `region_margin_px` | 4 | A régió köré (a buborékon belül) vett kontextusmargó. |
| `workers` / `queue_size` | 2 / 32 | Párhuzamos Tesseract-folyamatok és a korlátos sor (plan.md 3. szakasz induló értékei). A PaddleOCR worker egyetlen tartós folyamatban sorosítja a kéréseket. |
| `model_sha256` | `hun`, `eng` | Tesseract: rögzített `tessdata_fast` nyelvi lenyomatok. PaddleOCR-profilnál a kulcsok `det` és `rec`; ezek az adott modell szerepének SHA-256 lenyomatai. Eltérés esetén a feladat el sem indul (`ocr_model_hash_mismatch`). |
