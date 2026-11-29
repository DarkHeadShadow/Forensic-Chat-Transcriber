"""Export alcsomag: JSON/CSV/TXT/HTML kimenetek és manifest.

Cél:
    Verziózott, forráshivatkozásokkal ellátott export konzisztens
    snapshotból, SHA-256 manifesttel (plan.md 8. szakasz).

Korlátozások:
    M0: csak helyfoglaló, implementáció M6-ban. HTML külső JS/font/CDN nélkül,
    escape-elve; CSV formula injection elleni védelemmel.
"""
