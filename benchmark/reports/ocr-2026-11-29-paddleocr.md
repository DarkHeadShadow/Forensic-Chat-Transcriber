# OCR-összevetés – 2026-11-29T22:42:25+00:00

Motor: **paddleocr paddleocr-3.7.0+paddle-3.3.1**, nyelvek `hun+eng`, PSM 6, OEM 1, 1 worker. Minták: 1800, futásidő: 1793.0 s, Motor csúcs-munkakészlete: 550.7 MiB.

Modell-lenyomatok: `det` 77e3b941cbac9625…, `rec` f80da2e8ecf0f12e…

Szintetikus minták Windows-betűkkel; valós felvételen eltérhet (lásd docs/OCR.md).

## Változatok (nyers, NFC)

| Változat | CER | hibás kar. / össz. | WER | ékezet helyes / össz. | pontos egyezés | üresnél kitalált szöveg | átl. idő (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `gray_norm` | 1.90% | 839 / 44190 | 10.80% | 5464 / 6030 | 1389 / 1800 | 0 / 180 | 988.8 |

## Kategóriák változatonként (CER, nyers)

| Csoport | `gray_norm` |
| --- | --- |
| category=accented | 3.71% (568/15300) |
| category=dates | 5.12% (258/5040) |
| category=emoji | 0.00% (0/1350) |
| category=emoji_only | kitalált: 0/90 |
| category=empty | kitalált: 0/90 |
| category=mixed | 0.06% (3/4680) |
| category=multiline | 0.10% (10/10440) |
| category=numbers | 0.00% (0/7380) |
| degraded=False | 1.86% (410/22095) |
| degraded=True | 1.94% (429/22095) |
| font=arial | 1.78% (157/8838) |
| font=calibri | 1.91% (169/8838) |
| font=segoe | 1.99% (176/8838) |
| font=tahoma | 1.97% (174/8838) |
| font=verdana | 1.84% (163/8838) |
| size=22 | 1.98% (291/14730) |
| size=30 | 1.77% (261/14730) |
| size=40 | 1.95% (287/14730) |
| style=blue_out | 1.96% (289/14730) |
| style=dark_in | 1.87% (276/14730) |
| style=light_in | 1.86% (274/14730) |

## Hibakategóriák (karakterszint, nyers)

| Kategória | `gray_norm` |
| --- | --- |
| accent | 296 |
| case | 48 |
| deletion | 489 |
| insertion | 1 |
| invented_text | 0 |
| letter | 2 |
| punctuation | 3 |

## Normalizált összevetés (gondolatjel, idézőjel, szóköz egységesítve)

| Változat | CER | WER |
| --- | --- | --- |
| `gray_norm` | 1.90% | 10.80% |
