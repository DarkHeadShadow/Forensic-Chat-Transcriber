# E2E benchmark – e2e-whatsapp-v3 (2026-12-01)

fct_engine 0.1.0a1 · 30 videó · profil: whatsapp-android · OCR: Tesseract (profil szerint)

> **Szintetikus felület**: a generátor és a felismerő ugyanarra a modellre épül, ezért az eredmény felső becslés; valódi Whatsapp-felvételre nem általánosítható. A ground truth gépi (single-source synthetic).

## BLIND (10 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 93.75% (120/128; 95% CI 88.1–96.8%) | >98% |
| Üzenet-recall (a videóban látott) | 93.75% (120/128; 95% CI 88.1–96.8%) | – |
| Precision | 88.24% (120/136; 95% CI 81.7–92.6%) | – |
| Téves összevonás | 0.00% (0/136; 95% CI 0.0–2.8%) | <0,1% |
| Téves szétválasztás | 6.25% (8/128; 95% CI 3.2–11.8%) | – |
| Sorrend | 100.00% (110/110; 95% CI 96.6–100.0%) | >99% |
| Irány | 100.00% (120/120; 95% CI 96.9–100.0%) | >99% |
| Idő (látható lábléc) | 99.17% (119/120; 95% CI 95.4–99.9%) | – |
| Teljes dátum normalizálása | 98.73% (78/79; 95% CI 93.2–99.8%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (136/136; 95% CI 97.2–100.0%) | 100% |
| Két azonos „OK” külön marad | 66.67% (2/3; 95% CI 20.8–93.8%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.08% (4/5307) / 0.08% (4/5307) | <2% |
| WER (teljesen látott, nyers) | 0.21% (2/972) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 14 / 136 | – |
| Szegmensek videónként | [2, 1, 1, 1, 1, 1, 1, 1, 1, 2] | 1 |
| Idő (összes / max / átlag, s) | 102.4 / 18.15 / 10.24 | – |
| Csúcsmemória (max, MiB) | 287.3 | – |

## TUNING (20 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 97.45% (267/274; 95% CI 94.8–98.8%) | >98% |
| Üzenet-recall (a videóban látott) | 97.45% (267/274; 95% CI 94.8–98.8%) | – |
| Precision | 95.02% (267/281; 95% CI 91.8–97.0%) | – |
| Téves összevonás | 0.00% (0/281; 95% CI 0.0–1.4%) | <0,1% |
| Téves szétválasztás | 2.55% (7/274; 95% CI 1.2–5.2%) | – |
| Sorrend | 100.00% (247/247; 95% CI 98.5–100.0%) | >99% |
| Irány | 100.00% (267/267; 95% CI 98.6–100.0%) | >99% |
| Idő (látható lábléc) | 98.88% (264/267; 95% CI 96.8–99.6%) | – |
| Teljes dátum normalizálása | 98.33% (118/120; 95% CI 94.1–99.5%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (281/281; 95% CI 98.7–100.0%) | 100% |
| Két azonos „OK” külön marad | 90.00% (9/10; 95% CI 59.6–98.2%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.24% (26/10795) / 0.24% (26/10795) | <2% |
| WER (teljesen látott, nyers) | 1.22% (24/1963) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 24 / 281 | – |
| Szegmensek videónként | [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1] | 1 |
| Idő (összes / max / átlag, s) | 270.4 / 24.48 / 13.52 | – |
| Csúcsmemória (max, MiB) | 296.1 | – |

## ALL (30 videó)

| Mérőszám | Eredmény | Cél |
| --- | --- | --- |
| Üzenet-recall (kiválasztott képkockákon látott) | 96.27% (387/402; 95% CI 93.9–97.7%) | >98% |
| Üzenet-recall (a videóban látott) | 96.27% (387/402; 95% CI 93.9–97.7%) | – |
| Precision | 92.81% (387/417; 95% CI 89.9–94.9%) | – |
| Téves összevonás | 0.00% (0/417; 95% CI 0.0–0.9%) | <0,1% |
| Téves szétválasztás | 3.73% (15/402; 95% CI 2.3–6.1%) | – |
| Sorrend | 100.00% (357/357; 95% CI 98.9–100.0%) | >99% |
| Irány | 100.00% (387/387; 95% CI 99.0–100.0%) | >99% |
| Idő (látható lábléc) | 98.97% (383/387; 95% CI 97.4–99.6%) | – |
| Teljes dátum normalizálása | 98.49% (196/199; 95% CI 95.7–99.5%) | – |
| Forráslefedettség (hash-ellenőrzött kivágás) | 100.00% (417/417; 95% CI 99.1–100.0%) | 100% |
| Két azonos „OK” külön marad | 84.62% (11/13; 95% CI 57.8–95.7%) | – |
| CER (teljesen látott, nyers / normalizált) | 0.19% (30/16102) / 0.19% (30/16102) | <2% |
| WER (teljesen látott, nyers) | 0.89% (26/2935) | – |
| CER (csak részben látott) | – | – |
| Szélső szelet (nem annotált, részlegesként jelölve; a precisionből kimarad) | 0 | – |
| Hamis / kimaradt (kiv. képk.) / kimaradt (videó) | 0 / 0 / 0 | – |
| Review-jelzést kapott üzenet | 38 / 417 | – |
| Szegmensek videónként | [1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1, 1, 1, 2] | 1 |
| Idő (összes / max / átlag, s) | 372.8 / 24.48 / 12.43 | – |
| Csúcsmemória (max, MiB) | 296.1 | – |

## Videónként

| # | rész | felbontás | téma | minta | üzenet | tiszta | összevonás | szétválasztás | kimaradt | szegmens | s |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | tuning | 720×1600 | dark | down_up | 15 | 15 | 0 | 0 | 0 | 1 | 14.61 |
| 1 | tuning | 1080×2400 | light | fast | 12 | 12 | 0 | 0 | 0 | 1 | 8.07 |
| 2 | blind | 720×1600 | dark | down | 12 | 8 | 0 | 4 | 0 | 2 | 8.26 |
| 3 | tuning | 720×1600 | dark | down | 16 | 16 | 0 | 0 | 0 | 1 | 10.83 |
| 4 | tuning | 1080×2400 | light | down_up | 12 | 12 | 0 | 0 | 0 | 1 | 13.39 |
| 5 | blind | 720×1600 | light | down | 12 | 12 | 0 | 0 | 0 | 1 | 8.0 |
| 6 | tuning | 1080×2400 | light | fast | 14 | 14 | 0 | 0 | 0 | 1 | 8.78 |
| 7 | tuning | 1440×3200 | light | pauses | 13 | 13 | 0 | 0 | 0 | 1 | 16.24 |
| 8 | blind | 1080×2400 | light | down | 13 | 13 | 0 | 0 | 0 | 1 | 10.99 |
| 9 | tuning | 1080×2400 | light | pauses | 10 | 10 | 0 | 0 | 0 | 1 | 10.59 |
| 10 | tuning | 1080×2400 | dark | down_up | 18 | 18 | 0 | 0 | 0 | 1 | 24.48 |
| 11 | blind | 720×1600 | light | fast | 16 | 16 | 0 | 0 | 0 | 1 | 9.84 |
| 12 | tuning | 1080×2400 | light | down | 10 | 10 | 0 | 0 | 0 | 1 | 9.06 |
| 13 | tuning | 720×1600 | dark | pauses | 11 | 11 | 0 | 0 | 0 | 1 | 8.75 |
| 14 | blind | 1080×2400 | dark | down | 12 | 12 | 0 | 0 | 0 | 1 | 10.33 |
| 15 | tuning | 720×1600 | light | down_up | 13 | 13 | 0 | 0 | 0 | 1 | 9.46 |
| 16 | tuning | 1440×3200 | dark | down | 16 | 16 | 0 | 0 | 0 | 1 | 15.8 |
| 17 | blind | 1080×2400 | light | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 12.62 |
| 18 | tuning | 1440×3200 | light | down | 11 | 11 | 0 | 0 | 0 | 1 | 12.53 |
| 19 | tuning | 1080×2400 | dark | pauses | 14 | 14 | 0 | 0 | 0 | 1 | 12.28 |
| 20 | blind | 720×1600 | light | fast | 11 | 11 | 0 | 0 | 0 | 1 | 6.45 |
| 21 | tuning | 1080×2400 | dark | down | 12 | 12 | 0 | 0 | 0 | 1 | 8.43 |
| 22 | tuning | 1080×2400 | dark | pauses | 16 | 16 | 0 | 0 | 0 | 1 | 19.21 |
| 23 | blind | 1080×2400 | light | down | 10 | 10 | 0 | 0 | 0 | 1 | 8.09 |
| 24 | tuning | 720×1600 | dark | down_up | 16 | 16 | 0 | 0 | 0 | 1 | 13.16 |
| 25 | tuning | 1440×3200 | dark | down_up | 12 | 5 | 0 | 7 | 0 | 2 | 17.34 |
| 26 | blind | 1080×2400 | light | down | 13 | 13 | 0 | 0 | 0 | 1 | 9.7 |
| 27 | tuning | 1440×3200 | dark | pauses | 16 | 16 | 0 | 0 | 0 | 1 | 23.64 |
| 28 | tuning | 1080×2400 | dark | down | 17 | 17 | 0 | 0 | 0 | 1 | 13.74 |
| 29 | blind | 1440×3200 | light | down | 15 | 11 | 0 | 4 | 0 | 2 | 18.15 |

Módszer: lásd `benchmark/run_e2e_benchmark.py` fejléce és docs/BENCHMARK.md.
