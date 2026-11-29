# ADR 0002 – Ügyadat-tárolás (SQLite, egyetlen író)

- **Állapot:** Elfogadásra javasolt (M0)
- **Dátum:** 2026-11-29
- **Forrás:** plan.md 4., 5. és 6.6 szakasz

## Kontextus

Az ügyadatnak hordozhatónak, tranzakcióbiztosnak, auditálhatónak és teljes szövegben kereshetőnek kell lennie, külön szerver nélkül.

## Döntés

1. Ügyenként egy **SQLite** adatbázis: `<ügymappa>/db/case.sqlite`, **FTS5** indexszel.
2. **A Python worker az egyetlen író.** A C# GUI csak **read-only** kapcsolatot nyit; módosítás csak IPC review paranccsal.
3. Minden kapcsolaton `PRAGMA foreign_keys=ON`; írás tranzakcióban.
4. **WAL** mód csak helyi lemezen. Hálózati megosztáson lévő ügymappánál a worker nem nyit aktív WAL adatbázist (felismerés és elutasítás/alternatív mód M1-ben).
5. Sémaváltozás csak számozott migrációval (`schema_migrations` tábla).
6. Az audit- és nyers OCR-rekordok alkalmazásszinten append-only; az audit hash-láncolt (manipulációjelző, nem változtathatatlansági garancia).
7. Az ügymappa szerkezete: `case.json`, `evidence/`, `derived/frames/`, `derived/crops/`, `db/case.sqlite`, `audit/`, `exports/`, `tmp/`. Az ügymappa sosem a repository része.

## Következmények

- (+) Egyfájlos, offline, jól archiválható tárolás; egyszerű export konzisztens snapshotból.
- (+) Az egyetlen író kizárja az írási versenyhelyzeteket a GUI és a worker között.
- (−) Párhuzamos többfelhasználós szerkesztés nem támogatott (MVP-n kívül).
