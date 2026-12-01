# AI OCR mérés – MiniCPM-OCR vs. befagyasztott baseline (2026-12-01)

fct_engine 0.1.0a1 · modell `hf.co/openbmb/MiniCPM-OCR-1.0-gguf:latest` (`1e5957df106945b5aa2…`) · futtató ollama 0.40.17 · prompt fct-ocr-hu/1

> **Szintetikus felület**: az eredmény felső becslés, valódi felvételre nem általánosítható. A baseline: Tesseract, `gray_norm`, PSM 6 (az M9 lezárásakor befagyasztott pipeline).

## A) Kivágásszintű mérés (szintetikus OCR-minták)

| Csoport | Motor | Eredmény | AI jobb / rosszabb / azonos | Jelzés: pontosság / fedés |
| --- | --- | --- | --- | --- |
| all | AI | CER 3.50% · WER 12.98% · kitalált szó 254/727 (34.9%) · üresre szöveg 12/12 · 877 ms | 14 / 54 / 52 | 1.0 / 1.0 |
| | baseline | CER 0.68% · WER 2.71% · kitalált szó 8/540 (1.5%) · üresre szöveg 0/12 · 208 ms | | |
| category=accented | AI | CER 8.92% · WER 36.31% · kitalált szó 61/168 (36.3%) · üresre szöveg 0/0 · 720 ms | 0 / 30 / 6 | None / None |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/168 (0.0%) · üresre szöveg 0/0 · 211 ms | | |
| category=dates | AI | CER 0.00% · WER 0.00% · kitalált szó 0/90 (0.0%) · üresre szöveg 0/0 · 670 ms | 0 / 0 / 18 | None / None |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/90 (0.0%) · üresre szöveg 0/0 · 210 ms | | |
| category=emoji | AI | CER 0.00% · WER 0.00% · kitalált szó 0/18 (0.0%) · üresre szöveg 0/0 · 359 ms | 0 / 0 / 12 | None / None |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/18 (0.0%) · üresre szöveg 0/0 · 195 ms | | |
| category=emoji_only | AI | CER 0.00% · WER 0.00% · kitalált szó 11/11 (100.0%) · üresre szöveg 6/6 · 391 ms | 0 / 6 / 0 | 1.0 / 1.0 |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/0 (0.0%) · üresre szöveg 0/6 · 191 ms | | |
| category=empty | AI | CER 0.00% · WER 0.00% · kitalált szó 176/176 (100.0%) · üresre szöveg 6/6 · 4221 ms | 0 / 6 / 0 | 1.0 / 1.0 |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/0 (0.0%) · üresre szöveg 0/6 · 185 ms | | |
| category=mixed | AI | CER 0.00% · WER 0.00% · kitalált szó 0/60 (0.0%) · üresre szöveg 0/0 · 489 ms | 6 / 0 / 6 | None / None |
| | baseline | CER 1.92% · WER 9.09% · kitalált szó 0/60 (0.0%) · üresre szöveg 0/0 · 210 ms | | |
| category=multiline | AI | CER 1.72% · WER 5.88% · kitalált szó 6/102 (5.9%) · üresre szöveg 0/0 · 1132 ms | 0 / 12 / 0 | None / None |
| | baseline | CER 0.00% · WER 0.00% · kitalált szó 0/102 (0.0%) · üresre szöveg 0/0 · 231 ms | | |
| category=numbers | AI | CER 0.00% · WER 0.00% · kitalált szó 0/102 (0.0%) · üresre szöveg 0/0 · 878 ms | 8 / 0 / 10 | None / None |
| | baseline | CER 2.85% · WER 8.33% · kitalált szó 8/102 (7.8%) · üresre szöveg 0/0 · 208 ms | | |

## B) Üzenetszintű mérés (e2e vak részek)

| Csoport | Motor | Eredmény | AI jobb / rosszabb / azonos | Jelzés: pontosság / fedés |
| --- | --- | --- | --- | --- |
| all | AI | CER 2.47% · WER 11.74% · kitalált szó 357/3169 (11.3%) · üresre szöveg 0/0 · 2245 ms | 0 / 177 / 216 | None / None |
| | baseline | CER 0.11% · WER 0.38% · kitalált szó 10/3169 (0.3%) · üresre szöveg 0/0 · 0 ms | | |
| messenger=signal | AI | CER 2.37% · WER 11.26% · kitalált szó 116/1092 (10.6%) · üresre szöveg 0/0 · 2176 ms | 0 / 50 / 87 | None / None |
| | baseline | CER 0.19% · WER 0.55% · kitalált szó 4/1092 (0.4%) · üresre szöveg 0/0 · 0 ms | | |
| messenger=viber | AI | CER 2.06% · WER 9.68% · kitalált szó 105/1105 (9.5%) · üresre szöveg 0/0 · 2388 ms | 0 / 57 / 79 | None / None |
| | baseline | CER 0.07% · WER 0.36% · kitalált szó 4/1105 (0.4%) · üresre szöveg 0/0 · 0 ms | | |
| messenger=whatsapp | AI | CER 3.05% · WER 14.61% · kitalált szó 136/972 (14.0%) · üresre szöveg 0/0 · 2162 ms | 0 / 70 / 50 | None / None |
| | baseline | CER 0.08% · WER 0.21% · kitalált szó 2/972 (0.2%) · üresre szöveg 0/0 · 0 ms | | |

