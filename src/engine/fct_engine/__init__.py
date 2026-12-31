"""FCT – Forensic Chat Transcriber feldolgozómotor (``fct_engine``).

Cél:
    Képernyőfelvételekből és lefényképezett kijelzők videóiból a látható chat
    üzenetek forráshoz visszavezethető rekonstrukciója (plan.md 2. szakasz).

Felelősség:
    A csomag gyökere csak a verzióazonosítót és a pipeline-azonosítót
    exportálja. A tényleges funkciók az alcsomagokban élnek
    (``cli``, ``ipc``, ``evidence``, ``video``, ``selection``, ``layout``,
    ``ocr``, ``reconstruction``, ``storage``, ``export``, ``review``).

Korlátozások:
    M0 állapot: csak a ``doctor`` környezetfelmérő parancs működik. A csomag
    importálása nem végezhet mellékhatást (fájl-, hálózati vagy
    subprocess-műveletet), mert a GUI és a tesztek is importálják.
"""

__all__ = ["__version__", "PIPELINE_ID"]

#: A motor szemantikus verziója. Minden audit- és exportrekordba bekerül,
#: ezért kiadáskor kötelező frissíteni (plan.md 5. szakasz – feldolgozó verzió).
__version__ = "0.1.0a2"

#: A feldolgozási lánc azonosítója. Az idempotens újrafuttatás
#: (plan.md 6.6) ebből és a konfiguráció/modell hash-ből képez kulcsot.
PIPELINE_ID = f"fct_engine/{__version__}"
