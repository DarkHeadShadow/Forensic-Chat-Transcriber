"""Beszélgetés-rekonstrukció alcsomag.

Cél:
    Egymás utáni viewportok szekvenciaillesztése, részleges üzenetek
    egyesítése, gap-ek és bizonytalanságok jelölése (plan.md 6.5).

Korlátozások:
    M0: csak helyfoglaló, implementáció M5-ben. Szövegazonosság önmagában
    soha nem deduplikál; bizonytalan összevonás kézi review-ra kerül.
"""
