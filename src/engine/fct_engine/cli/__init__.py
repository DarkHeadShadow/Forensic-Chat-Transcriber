"""Parancssori felület (CLI) alcsomag.

Cél:
    A plan.md 7. szakaszában rögzített parancsok (``doctor``, ``case init``,
    ``ingest``, ``process``, ``verify``, ``export``) fokozatos megvalósítása.

Felelősség:
    Argumentumfeldolgozás, kilépési kódok, gépi JSON kimenet. Üzleti logikát
    nem tartalmaz; a többi alcsomag szolgáltatásait hívja.

Korlátozások:
    M0: csak a ``doctor`` parancs implementált. A progress soha nem kerülhet
    a stdout-ra, hogy ne keveredjen gépi kimenettel vagy exporttal.
"""
