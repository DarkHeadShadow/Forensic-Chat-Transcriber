"""Tárolás alcsomag: SQLite ügyadatbázis, migrációk, audit hash-lánc.

Cél:
    A plan.md 5. szakaszában rögzített táblák, FTS5 index és append-only
    audit kezelése; a Python worker az adatbázis egyetlen írója.

Korlátozások:
    M0: csak helyfoglaló, implementáció M1-ben. ``foreign_keys=ON``, WAL csak
    helyi lemezen; hálózati megosztáson aktív WAL adatbázis nem használható.
"""
