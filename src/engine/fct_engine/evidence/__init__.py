"""Bizonyítékkezelés alcsomag.

Cél:
    Forrásfájlok read-only ingestje, streaming SHA-256 (opcionálisan SHA-512)
    számítás, metaadat-rögzítés és hash-ellenőrzés (plan.md 5. szakasz).

Korlátozások:
    M0: csak helyfoglaló, implementáció M1-ben. A forrásfájl soha nem
    módosítható; hash-eltérés esetén INVALID állapot és exporttiltás.
"""
