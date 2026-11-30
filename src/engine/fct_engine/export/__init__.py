"""Export alcsomag: JSON/CSV/TXT/HTML kimenetek és manifest (M6).

Cél:
    Verziózott, forráshivatkozásokkal ellátott export konzisztens
    snapshotból, SHA-256 manifesttel (plan.md 8. szakasz).

Modulok:
    ``snapshot`` (tartalom és változatok), ``writers`` (formátumok),
    ``branding`` (jóváhagyott logó, paletta), ``service`` (fájlok, manifest,
    napló, ellenőrzés). Leírás: docs/EXPORT.md.

Korlátozások:
    HTML külső JS/font/CDN nélkül, escape-elve, CSP-vel; CSV formula
    injection elleni védelemmel; létező fájlt nem ír felül.
"""
