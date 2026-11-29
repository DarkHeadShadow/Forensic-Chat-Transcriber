"""Videódekódolás alcsomag.

Cél:
    ffprobe validáció, stream-választás, PTS-helyes, streamelt dekódolás,
    forgatás és változó FPS kezelése (plan.md 6.1).

Korlátozások:
    M0: csak helyfoglaló, implementáció M2-ben. A teljes videó nem tölthető
    RAM-ba; hiányzó PTS külön állapot, FPS-ből nem számolunk hamis pontosságot.
"""
