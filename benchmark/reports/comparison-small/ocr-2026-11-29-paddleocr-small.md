# OCR-összevetés – 2026-11-29T22:09:30+00:00

Motor: **paddleocr paddleocr-3.7.0+paddle-3.3.1**, nyelvek `hun+eng`, PSM 6, OEM 1, 1 worker. Minták: 120, futásidő: 103.6 s, Motor csúcs-munkakészlete: 500.7 MiB.

Modell-lenyomatok: `det` 77e3b941cbac9625…, `rec` f80da2e8ecf0f12e…

Szintetikus minták Windows-betűkkel; valós felvételen eltérhet (lásd docs/OCR.md).

## Változatok (nyers, NFC)

| Változat | CER | hibás kar. / össz. | WER | ékezet helyes / össz. | pontos egyezés | üresnél kitalált szöveg | átl. idő (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `gray_norm` | 1.93% | 57 / 2946 | 11.05% | 363 / 402 | 93 / 120 | 0 / 12 | 856.4 |

## Kategóriák változatonként (CER, nyers)

| Csoport | `gray_norm` |
| --- | --- |
| category=accented | 3.82% (39/1020) |
| category=dates | 5.36% (18/336) |
| category=emoji | 0.00% (0/90) |
| category=emoji_only | kitalált: 0/6 |
| category=empty | kitalált: 0/6 |
| category=mixed | 0.00% (0/312) |
| category=multiline | 0.00% (0/696) |
| category=numbers | 0.00% (0/492) |
| degraded=False | 1.83% (27/1473) |
| degraded=True | 2.04% (30/1473) |
| font=segoe | 1.93% (57/2946) |
| size=30 | 1.93% (57/2946) |
| style=blue_out | 1.93% (19/982) |
| style=dark_in | 1.93% (19/982) |
| style=light_in | 1.93% (19/982) |

## Hibakategóriák (karakterszint, nyers)

| Kategória | `gray_norm` |
| --- | --- |
| accent | 18 |
| deletion | 39 |
| invented_text | 0 |

## Normalizált összevetés (gondolatjel, idézőjel, szóköz egységesítve)

| Változat | CER | WER |
| --- | --- | --- |
| `gray_norm` | 1.93% | 11.05% |
