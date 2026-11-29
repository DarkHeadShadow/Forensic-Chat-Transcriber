# Szerződések (contracts)

A JSON sémafájlokban a JSON nem enged kommentet, ezért a magyarázatok a szabványos `$comment` kulcsszóban és ebben a kísérő dokumentumban szerepelnek (plan.md 13. szakasz).

| Fájl | Állapot | Leírás |
| --- | --- | --- |
| `ipc.schema.json` | Tervezet (M0) | A C# GUI és a Python worker közötti JSON Lines üzenetboríték. Döntés: [docs/adr/0001-ipc.md](../docs/adr/0001-ipc.md). A payload típusonkénti sémája M7-ben készül. |
| `export.schema.json` | Helyfoglaló (M0) | A JSON export sémája; kidolgozás M6-ban. |

Szabály: a sémák verziója a külső szerződés része. Bármely nem visszafelé kompatibilis változás új `schema_version` értéket kap, és a régi verziót a fogadó fél elutasítja (nem próbálja „értelmezni”).
