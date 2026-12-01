# E2E benchmark – e2e-whatsapp-v2 (2026-12-01)

fct_engine 0.1.0a1 · 30 videó · profil: whatsapp-android · OCR: Tesseract (profil szerint)

> **Szintetikus felület**: a generátor és a felismerő ugyanarra a modellre épül, ezért az eredmény felső becslés; valódi Whatsapp-felvételre nem általánosítható. A ground truth gépi (single-source synthetic).

## BLIND (10 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 96.48% (137/142; 95% CI 92.0–98.5%) | >98% |
| Üzenet-recall (a videóban látott) | 96.48% (137/142; 95% CI 92.0–98.5%) | – |
| Precision | 94.48% (137/145; 95% CI 89.5–97.2%) | – |
| Téves összevonás | 0.00% (0/145; 95% CI 0.0–2.6%) | <0,1% |
| Téves szétválasztás | 2.82% (4/142; 95% CI 1.1–7.0%) | – |
| Sorrend | 100.00% (127/127; 95% CI 97.1–100.0%) | >99% |
| Irány | 100.00% (137/137; 95% CI 97.3–100.0%) | >99% |
| Idő (látható lábléc) | 98.54% (135/137; 95% CI 94.8–99.6%) | – |
| Teljes dátum normalizálása | 96.08% (49/51; 95% CI 86.8–98.9%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (145/145; 95% CI 97.4–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (6/6; 95% CI 61.0–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.64% (34/5288) / 0.64% (34/5288) | <2% |
| WER (teljesen látott, nyers) | 1.93% (19/987) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 1 / 1 | – |
| Review-jelzést kapott üzenet | 15 / 145 | – |
| Szegmensek videónként | [1, 1, 1, 1, 1, 1, 1, 1, 2, 1] | 1 |
| Idő (összes / max / átlag, s) | 123.1 / 17.61 / 12.31 | – |
| Csúcsmemória (max, MiB) | 294.5 | – |

## TUNING (20 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 99.25% (265/267; 95% CI 97.3–99.8%) | >98% |
| Üzenet-recall (a videóban látott) | 99.25% (265/267; 95% CI 97.3–99.8%) | – |
| Precision | 98.51% (265/269; 95% CI 96.2–99.4%) | – |
| Téves összevonás | 0.00% (0/269; 95% CI 0.0–1.4%) | <0,1% |
| Téves szétválasztás | 0.75% (2/267; 95% CI 0.2–2.7%) | – |
| Sorrend | 100.00% (245/245; 95% CI 98.5–100.0%) | >99% |
| Irány | 100.00% (265/265; 95% CI 98.6–100.0%) | >99% |
| Idő (látható lábléc) | 98.87% (262/265; 95% CI 96.7–99.6%) | – |
| Teljes dátum normalizálása | 97.39% (112/115; 95% CI 92.6–99.1%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (270/270; 95% CI 98.6–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (8/8; 95% CI 67.6–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.13% (14/11090) / 0.13% (14/11090) | <2% |
| WER (teljesen látott, nyers) | 0.63% (13/2075) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 1 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 22 / 269 | – |
| Szegmensek videónként | [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 238.0 / 22.82 / 11.9 | – |
| Csúcsmemória (max, MiB) | 284.0 | – |

## ALL (30 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 98.29% (402/409; 95% CI 96.5–99.2%) | >98% |
| Üzenet-recall (a videóban látott) | 98.29% (402/409; 95% CI 96.5–99.2%) | – |
| Precision | 97.10% (402/414; 95% CI 95.0–98.3%) | – |
| Téves összevonás | 0.00% (0/414; 95% CI 0.0–0.9%) | <0,1% |
| Téves szétválasztás | 1.47% (6/409; 95% CI 0.7–3.2%) | – |
| Sorrend | 100.00% (372/372; 95% CI 99.0–100.0%) | >99% |
| Irány | 100.00% (402/402; 95% CI 99.1–100.0%) | >99% |
| Idő (látható lábléc) | 98.76% (397/402; 95% CI 97.1–99.5%) | – |
| Teljes dátum normalizálása | 96.99% (161/166; 95% CI 93.1–98.7%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (415/415; 95% CI 99.1–100.0%) | 100% |
| Két azonos „OK” külön marad | 100.00% (14/14; 95% CI 78.5–100.0%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.29% (48/16378) / 0.29% (48/16378) | <2% |
| WER (teljesen látott, nyers) | 1.05% (32/3062) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 1 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 1 / 1 | – |
| Review-jelzést kapott üzenet | 37 / 414 | – |
| Szegmensek videónként | [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1, 1, 1, 2, 1, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 361.2 / 22.82 / 12.04 | – |
| Csúcsmemória (max, MiB) | 294.5 | – |

## Videónként

| # | rész | felbontás | téma | minta | üzenet | tiszta | összevonás | szétválasztás | kimaradt | szegmens | s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | tuning | 1080×2400 | dark | down | 13 | 13 | 0 | 0 | 0 | 1 | 8.64 |
| 1 | tuning | 1080×2400 | light | down_up | 11 | 11 | 0 | 0 | 0 | 1 | 10.93 |
| 2 | blind | 1440×3200 | dark | down | 16 | 16 | 0 | 0 | 0 | 1 | 11.93 |
| 3 | tuning | 720×1600 | dark | pauses | 13 | 13 | 0 | 0 | 0 | 1 | 8.37 |
| 4 | tuning | 720×1600 | dark | pauses | 16 | 16 | 0 | 0 | 0 | 1 | 14.38 |
| 5 | blind | 1080×2400 | light | pauses | 12 | 12 | 0 | 0 | 0 | 1 | 11.3 |
| 6 | tuning | 1080×2400 | light | down_up | 16 | 16 | 0 | 0 | 0 | 1 | 22.82 |
| 7 | tuning | 720×1600 | light | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 10.95 |
| 8 | blind | 720×1600 | dark | down | 10 | 9 | 0 | 0 | 1 | 1 | 6.37 |
| 9 | tuning | 720×1600 | light | fast | 13 | 13 | 0 | 0 | 0 | 1 | 7.84 |
| 10 | tuning | 1440×3200 | dark | down | 15 | 15 | 0 | 0 | 0 | 1 | 12.69 |
| 11 | blind | 1080×2400 | dark | down | 17 | 17 | 0 | 0 | 0 | 1 | 14.82 |
| 12 | tuning | 720×1600 | light | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 11.16 |
| 13 | tuning | 1080×2400 | dark | down | 11 | 11 | 0 | 0 | 0 | 1 | 6.8 |
| 14 | blind | 1080×2400 | light | pauses | 15 | 15 | 0 | 0 | 0 | 1 | 13.41 |
| 15 | tuning | 1080×2400 | dark | down | 12 | 12 | 0 | 0 | 0 | 1 | 9.38 |
| 16 | tuning | 1080×2400 | dark | down_up | 14 | 14 | 0 | 0 | 0 | 1 | 19.57 |
| 17 | blind | 1080×2400 | dark | down | 10 | 10 | 0 | 0 | 0 | 1 | 8.99 |
| 18 | tuning | 1080×2400 | dark | pauses | 12 | 12 | 0 | 0 | 0 | 1 | 12.17 |
| 19 | tuning | 1080×2400 | dark | pauses | 10 | 10 | 0 | 0 | 0 | 1 | 11.42 |
| 20 | blind | 1080×2400 | light | fast | 12 | 12 | 0 | 0 | 0 | 1 | 8.55 |
| 21 | tuning | 720×1600 | light | fast | 17 | 15 | 0 | 2 | 0 | 2 | 9.11 |
| 22 | tuning | 720×1600 | dark | fast | 15 | 15 | 0 | 0 | 0 | 1 | 9.52 |
| 23 | blind | 1080×2400 | dark | down_up | 14 | 14 | 0 | 0 | 0 | 1 | 16.62 |
| 24 | tuning | 1080×2400 | dark | down_up | 12 | 12 | 0 | 0 | 0 | 1 | 14.52 |
| 25 | tuning | 720×1600 | dark | down_up | 13 | 13 | 0 | 0 | 0 | 1 | 11.29 |
| 26 | blind | 720×1600 | light | pauses | 18 | 14 | 0 | 4 | 0 | 2 | 13.53 |
| 27 | tuning | 1080×2400 | light | pauses | 12 | 12 | 0 | 0 | 0 | 1 | 11.65 |
| 28 | tuning | 1440×3200 | light | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 14.82 |
| 29 | blind | 1440×3200 | dark | down | 18 | 18 | 0 | 0 | 0 | 1 | 17.61 |

Módszer: lásd `benchmark/run_e2e_benchmark.py` fejléce és docs/BENCHMARK.md.
