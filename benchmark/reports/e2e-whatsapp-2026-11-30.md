# E2E benchmark – e2e-whatsapp-v1 (2026-11-30)

fct_engine 0.1.0a1 · 30 videó · profil: whatsapp-android · OCR: Tesseract (profil szerint)

> **Szintetikus felület**: a generátor és a felismerő ugyanarra a modellre épül, ezért az eredmény felső becslés; valódi Whatsapp-felvételre nem általánosítható. A ground truth gépi (single-source synthetic).

## BLIND (10 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 91.41% (117/128; 95% CI 85.3–95.1%) | >98% |
| Üzenet-recall (a videóban látott) | 91.41% (117/128; 95% CI 85.3–95.1%) | – |
| Precision | 81.82% (117/143; 95% CI 74.7–87.3%) | – |
| Téves összevonás | 2.10% (3/143; 95% CI 0.7–6.0%) | <0,1% |
| Téves szétválasztás | 8.59% (11/128; 95% CI 4.9–14.7%) | – |
| Sorrend | 100.00% (107/107; 95% CI 96.5–100.0%) | >99% |
| Irány | 100.00% (117/117; 95% CI 96.8–100.0%) | >99% |
| Idő (látható lábléc) | 98.29% (115/117; 95% CI 94.0–99.5%) | – |
| Teljes dátum normalizálása | 96.61% (57/59; 95% CI 88.5–99.1%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (143/143; 95% CI 97.4–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (4/4; 95% CI 51.0–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.75% (37/4920) / 0.75% (37/4920) | <2% |
| WER (teljesen látott, nyers) | 1.66% (15/901) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 16 / 143 | – |
| Szegmensek videónként | [1, 2, 1, 1, 1, 1, 1, 1, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 132.5 / 21.18 / 13.25 | – |
| Csúcsmemória (max, MiB) | 237.5 | – |

## TUNING (20 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 99.24% (261/263; 95% CI 97.3–99.8%) | >98% |
| Üzenet-recall (a videóban látott) | 99.24% (261/263; 95% CI 97.3–99.8%) | – |
| Precision | 98.49% (261/265; 95% CI 96.2–99.4%) | – |
| Téves összevonás | 0.00% (0/265; 95% CI 0.0–1.4%) | <0,1% |
| Téves szétválasztás | 0.76% (2/263; 95% CI 0.2–2.7%) | – |
| Sorrend | 100.00% (241/241; 95% CI 98.4–100.0%) | >99% |
| Irány | 100.00% (261/261; 95% CI 98.6–100.0%) | >99% |
| Idő (látható lábléc) | 97.32% (254/261; 95% CI 94.6–98.7%) | – |
| Teljes dátum normalizálása | 97.56% (120/123; 95% CI 93.1–99.2%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (265/265; 95% CI 98.6–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (6/6; 95% CI 61.0–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.56% (60/10639) / 0.56% (60/10639) | <2% |
| WER (teljesen látott, nyers) | 1.62% (32/1978) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 24 / 265 | – |
| Szegmensek videónként | [1, 1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 240.9 / 21.06 / 12.05 | – |
| Csúcsmemória (max, MiB) | 246.2 | – |

## ALL (30 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 96.68% (378/391; 95% CI 94.4–98.0%) | >98% |
| Üzenet-recall (a videóban látott) | 96.68% (378/391; 95% CI 94.4–98.0%) | – |
| Precision | 92.65% (378/408; 95% CI 89.7–94.8%) | – |
| Téves összevonás | 0.74% (3/408; 95% CI 0.2–2.1%) | <0,1% |
| Téves szétválasztás | 3.32% (13/391; 95% CI 1.9–5.6%) | – |
| Sorrend | 100.00% (348/348; 95% CI 98.9–100.0%) | >99% |
| Irány | 100.00% (378/378; 95% CI 99.0–100.0%) | >99% |
| Idő (látható lábléc) | 97.62% (369/378; 95% CI 95.5–98.7%) | – |
| Teljes dátum normalizálása | 97.25% (177/182; 95% CI 93.7–98.8%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (408/408; 95% CI 99.1–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (10/10; 95% CI 72.2–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.62% (97/15559) / 0.62% (97/15559) | <2% |
| WER (teljesen látott, nyers) | 1.63% (47/2879) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 40 / 408 | – |
| Szegmensek videónként | [1, 1, 1, 1, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 373.4 / 21.18 / 12.45 | – |
| Csúcsmemória (max, MiB) | 246.2 | – |

## Videónként

| # | rész | felbontás | téma | minta | üzenet | tiszta | összevonás | szétválasztás | kimaradt | szegmens | s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | tuning | 1080×2400 | light | down_up | 10 | 10 | 0 | 0 | 0 | 1 | 15.54 |
| 1 | tuning | 720×1600 | dark | down | 15 | 15 | 0 | 0 | 0 | 1 | 14.3 |
| 2 | blind | 1080×2400 | dark | fast | 14 | 14 | 0 | 0 | 0 | 1 | 10.13 |
| 3 | tuning | 1440×3200 | dark | fast | 11 | 11 | 0 | 0 | 0 | 1 | 13.32 |
| 4 | tuning | 1440×3200 | dark | down | 10 | 8 | 0 | 2 | 0 | 2 | 14.93 |
| 5 | blind | 1080×2400 | light | down_up | 16 | 8 | 2 | 8 | 0 | 2 | 21.18 |
| 6 | tuning | 1080×2400 | light | fast | 14 | 14 | 0 | 0 | 0 | 1 | 10.13 |
| 7 | tuning | 1440×3200 | dark | down | 16 | 16 | 0 | 0 | 0 | 1 | 16.69 |
| 8 | blind | 720×1600 | light | down | 12 | 12 | 0 | 0 | 0 | 1 | 7.28 |
| 9 | tuning | 1440×3200 | light | down | 10 | 10 | 0 | 0 | 0 | 1 | 8.56 |
| 10 | tuning | 720×1600 | light | pauses | 13 | 13 | 0 | 0 | 0 | 1 | 11.28 |
| 11 | blind | 1080×2400 | light | fast | 10 | 10 | 0 | 0 | 0 | 1 | 7.29 |
| 12 | tuning | 720×1600 | dark | down | 14 | 14 | 0 | 0 | 0 | 1 | 10.48 |
| 13 | tuning | 720×1600 | dark | down | 18 | 18 | 0 | 0 | 0 | 1 | 12.44 |
| 14 | blind | 720×1600 | dark | pauses | 14 | 11 | 1 | 3 | 0 | 1 | 15.19 |
| 15 | tuning | 1080×2400 | dark | pauses | 11 | 11 | 0 | 0 | 0 | 1 | 10.97 |
| 16 | tuning | 720×1600 | dark | pauses | 12 | 12 | 0 | 0 | 0 | 1 | 9.19 |
| 17 | blind | 1440×3200 | dark | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 17.19 |
| 18 | tuning | 720×1600 | dark | down | 10 | 10 | 0 | 0 | 0 | 1 | 5.63 |
| 19 | tuning | 1440×3200 | dark | down_up | 12 | 12 | 0 | 0 | 0 | 1 | 21.06 |
| 20 | blind | 1080×2400 | light | pauses | 12 | 12 | 0 | 0 | 0 | 1 | 12.58 |
| 21 | tuning | 1080×2400 | dark | down | 16 | 16 | 0 | 0 | 0 | 1 | 12.0 |
| 22 | tuning | 1080×2400 | dark | down | 15 | 15 | 0 | 0 | 0 | 1 | 12.89 |
| 23 | blind | 1440×3200 | dark | down | 11 | 11 | 0 | 0 | 0 | 1 | 14.57 |
| 24 | tuning | 1080×2400 | dark | down | 14 | 14 | 0 | 0 | 0 | 1 | 11.14 |
| 25 | tuning | 1440×3200 | dark | down | 14 | 14 | 0 | 0 | 0 | 1 | 10.66 |
| 26 | blind | 1080×2400 | light | pauses | 11 | 11 | 0 | 0 | 0 | 1 | 10.89 |
| 27 | tuning | 720×1600 | light | fast | 14 | 14 | 0 | 0 | 0 | 1 | 8.11 |
| 28 | tuning | 720×1600 | dark | down_up | 14 | 14 | 0 | 0 | 0 | 1 | 11.61 |
| 29 | blind | 1080×2400 | dark | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 16.21 |

Módszer: lásd `benchmark/run_e2e_benchmark.py` fejléce és docs/BENCHMARK.md.
