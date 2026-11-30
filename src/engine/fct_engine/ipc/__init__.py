"""IPC alcsomag: a C# GUI és a Python worker közötti kommunikáció.

Cél:
    UTF-8 JSON Lines üzenetváltás stdin/stdout-on, a stderr kizárólag
    diagnosztika (plan.md 3. szakasz, docs/adr/0001-ipc.md).

Felelősség:
    Üzenetboríték (``schema_version``, ``request_id``, ``job_id``, ``type``,
    ``payload``) validálása, sémaverzió-ütközés esetén leállás.

Modulok:
    ``protocol`` (boríték, verzió), ``worker`` (parancsok, háttérfeladatok,
    heartbeat). Leírás: docs/DESKTOP.md.

Korlátozások:
    Hálózati port nem nyitható; chat szöveg nem kerülhet a diagnosztikai logba.
"""
