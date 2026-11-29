# Forenzikai irányelvek

Állapot: M0. A plan.md 2., 5., 6. és 15. szakaszának összefoglalása; ellentmondás esetén a plan.md az irányadó.

## Alapelvek

1. **A forrás érinthetetlen.** A bizonyítékfájl read-only; streaming SHA-256 (opcionálisan SHA-512) import és feldolgozás végén is. Eltérés → `INVALID`, export tiltva. A hash egyezése önmagában nem igazolja az eredeti felvétel hitelességét.
2. **Minden adat visszavezethető.** Minden üzenet forrása: evidence hash, frame ID, PTS, bbox (eredeti, orientált frame pixelkoordinátában), crop hash, pipeline verzió.
3. **Nem találunk ki adatot.** Hiányzó szöveget nem pótolunk; felismerhetetlen emojit jelölünk, nem helyettesítünk. Személyt nem azonosítunk pusztán buborékpozícióból. Ismeretlen időzóna ismeretlen marad.
4. **Szövegazonosság önmagában nem deduplikál.** Két külön „OK” buborék két külön üzenet. Bizonytalan összevonás kézi review-ra kerül.
5. **Ellentmondásnál jelölünk, nem rendezünk kényszerrel.** Hiányos lefedettség → gap rekord okkal és videóintervallummal.
6. **Nyers megfigyelés nem írható felül** sem OCR újrafuttatással, sem kézi javítással, sem (később) AI-val. A javítás új revízió, új audit eseménnyel.
7. **Review státuszok:** `unreviewed`, `needs_review`, `verified`, `corrected`, `unreadable`, `excluded`. Nem ellenőrzött üzenet exportban nem jelenhet meg hitelesítettként.
8. **Az export nem automatikusan hiteles jegyzőkönyv.** A manifest dokumentálja a szűrést, darabszámokat, pipeline verziót.
9. **Tesztadat** kizárólag mesterséges vagy jogszerűen anonimizált; valódi ügyadat soha nem kerül Gitbe.

## Audit

Audit esemény: UTC, actor, action, object_id, canonical JSON, `previous_hash`, `event_hash`. A hash-lánc manipulációjelző, nem változtathatatlansági garancia. Naplózandó: import, konfiguráció, modellhash, döntések, javítások, export. A normál log nem tartalmazhat chat szöveget.
