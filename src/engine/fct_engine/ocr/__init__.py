"""OCR alcsomag: semleges ``OcrEngine`` protokoll és motoradapterek.

Cél:
    ``recognize(image, languages, config) -> OcrResult`` interfész;
    Tesseract baseline, PaddleOCR összehasonlító jelölt (plan.md 6.4, 14.).

Korlátozások:
    M0: csak helyfoglaló, implementáció M4-ben. Generatív AI (pl. MiniCPM)
    az M10 AI kapuig tilos. Az eredeti crop változatlan marad.
"""
