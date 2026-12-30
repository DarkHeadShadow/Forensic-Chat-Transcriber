# `signal-android` profil

Signal Android chatfelvételekhez (álló kép, világos és sötét téma). A JSON nem enged kommentet, ezért a mezők leírása itt található (plan.md 13. szakasz). A küszöbök **szintetikus, nyilvános képernyőképek alapján közelített felületen** kalibráltak (M3); valódi felvételeken (M8 benchmark) újra kell hangolni őket. Az algoritmus és a mérések: [docs/LAYOUT.md](../../docs/LAYOUT.md).

## `selection`

A `generic` profil értékei ([../generic/README.md](../generic/README.md)), két eltéréssel:

| Kulcs | Érték | Miért |
| --- | --- | --- |
| `roi_top_frac` | 0,125 | A nem görgő fejléc (állapotsor + eszköztár ≈ 80 dp) kimarad. Így az átfedés a görgő területhez mérhető: ROI nélkül ~0,39, ROI-val 0,52 a mért valós átfedés (cél: 0,5). |
| `roi_bottom_frac` | 0,1 | A beviteli sáv (≈ 64 dp) kimarad. |

## `layout`

Egység: dp, ahol `d = képszélesség / 360` px/dp. A szín csak kiegészítő jel, a döntés geometriai (plan.md 6.3).

| Kulcs | Jelentés |
| --- | --- |
| `bg_delta` | Csatornánkénti eltérés a háttértől, amely fölött a pixel „nem háttér”. |
| `min_bg_fraction` | A bal és jobb szélső 4 dp-s sáv ekkora része legyen háttérszínű; különben (tapéta, fénykép, színsáv) `unsupported`. |
| `open_dp` | Nyitó szűrő mérete: eltávolítja a vékony szöveget és ikonokat; az ennél kisebb látható buborékszelet nem ismerhető fel. |
| `inner_margin_dp`, `ring_dp` | A buborékon belüli elemzés befelé erodált területe (az élsimított szél ne legyen „szöveg”), illetve a kitöltőszín mérésére szolgáló szélső gyűrű. |
| `header_min_dp`, `header_search_frac`, `header_gap_dp` | Fejléc-keresés: a felső sáv tartalomblokkja, legalább ennyi dp, a határ a blokk utáni hézagban legfeljebb ennyivel lejjebb. |
| `composer_search_frac`, `composer_gap_dp` | Beviteli sáv keresése alulról. |
| `min_bubble_h_dp`, `min_bubble_w_dp`, `min_partial_h_dp` | Buborék minimális mérete; a nézetablak szélén levágott darabnál kisebb magasság is elég. |
| `min_fill_ratio`, `min_partial_fill_ratio` | A befoglaló téglalap kitöltöttsége (lekerekített téglalap ≈ 0,9; levágott rövid darab ≈ 0,7). |
| `edge_margin_max_dp`, `avatar_edge_margin_max_dp`, `min_opposite_gap_dp` | Irány: kimenő a jobb margóhoz igazodik (≤ 20 dp), bejövő a bal margóhoz (≤ 64 dp, csoportban avatarral), a túloldalon legalább 40 dp szabad. Különben az irány `unknown`. |
| `partial_edge_tol_dp`, `straight_edge_min` | Csonkoltság: a nézetablak szélét érinti, és az ottani sor kiterjedése ≥ 0,9 (egyenes vágás, nem lekerekített sarok). |
| `region_delta`, `region_open_dp`, `region_min_h_dp`, `region_min_w_frac`, `quote_uniform_min` | Buboréken belüli alrégiók: a kitöltéstől eltérő, vastag területek; egyszínű → idézet, sokszínű → csatolmány. |
| `text_delta`, `line_merge_gap_dp` | Szövegpixel a kitöltéssel kontrasztos pixel; sorok a vetület szakaszai. |
| `footer_cluster_gap_dp`, `footer_right_dp`, `footer_min_left_frac`, `footer_small_frac` | Lábléc (idő, kézbesítés): az utolsó sor jobbra zárt, különálló csoportja, nem magasabb a törzssoroknál. Keskeny buborékban (pl. „OK”) a lábléc a legszélesebb sor, ezért nem válik le balról; ilyenkor a jobbra zárt utolsó sor akkor lábléc, ha legfeljebb a legmagasabb törzssor 0,9-szerese (kisebb betűméret). |
| `sender_color_delta` | Feladócímke (csoport, bejövő): színben eltérő vagy telített első sor. |
| `reaction_delta`, `reaction_search_dp`, `reaction_attach_dp`, `reaction_max_h_dp`, `reaction_max_w_dp` | Reakció: a buborék aljához tapadó kis elem; reakciónyi elem soha nem buborék. |
| `avatar_max_dp` | Avatar: bal oldali kör, a bejövő buborék aljához igazítva. |
| `date_center_tol_frac`, `date_max_h_dp`, `date_min_w_dp`, `date_word_gap_dp` | Dátumelválasztó: buborékon kívüli, középre igazított rövid szöveg, legalább 14 dp széles; a szavai (legfeljebb 24 dp köz) egy régióba vonódnak; a nézetablak szélét érintő folt nem dátum (adapter 0.3.0). |
| `system_bar_max_h_dp` | A legalsó, ennél alacsonyabb tartalomsáv rendszersáv, ha fölötte magasabb áll; a beviteli sáv a fölötte lévő (adapter 0.3.1, valós felvétel alapján). |
| `edge_overlay_max_dp` | A képernyő szélét érintő, ennél nem nagyobb elem lebegő rátét, nem buborék; 0 = kikapcsolva (adapter 0.3.1). |
| `floating_pill_max_h_dp` | Középen lebegő, ennél nem magasabb felület a ragadós dátumcímke, nem buborék (adapter 0.3.2). |
| `emoji_rows`, `emoji_*` | Buborék nélküli nagy emojik sora egy üzenet: méret, sorköz, igazítás, telítettség és kitöltöttség küszöbei. |
| `tolerate_textless_unknown` | A szöveg nélküli, bizonytalan irányú elem csak `uncertain` státuszt ad, ha van ismert irányú buborék. |
| `max_unknown_fraction` | Ha az ismeretlen irányú buborékok aránya ennél nagyobb: `unsupported`; ha 0-nál nagyobb: `uncertain`. |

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
