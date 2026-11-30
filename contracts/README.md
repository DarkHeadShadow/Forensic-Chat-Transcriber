# Szerződések (contracts)

A JSON sémafájlokban a JSON nem enged kommentet, ezért a magyarázatok a szabványos `$comment` kulcsszóban és ebben a kísérő dokumentumban szerepelnek (plan.md 13. szakasz).

| Fájl | Állapot | Leírás |
| --- | --- | --- |
| `ipc.schema.json` | **1-es verzió (M7)** | A C# GUI és a Python worker közötti JSON Lines üzenetboríték. Döntés: [docs/adr/0001-ipc.md](../docs/adr/0001-ipc.md); parancsok és payloadok: [docs/DESKTOP.md](../docs/DESKTOP.md). |
| `export.schema.json` | **1-es verzió (M6)** | A JSON export: fejrész (változat, részlegesség, darabszámok, bizonyítékok, feladatok, gapek) és üzenetek, státusszal és forráshivatkozással. Leírás: [docs/EXPORT.md](../docs/EXPORT.md). |
| `export-manifest.schema.json` | **1-es verzió (M6)** | Az export-manifest: fájlok SHA-256 lenyomata, beállítások, kihagyások. Ellenőrzés: `verify-export`. |

Szabály: a sémák verziója a külső szerződés része. Bármely nem visszafelé kompatibilis változás új `schema_version` értéket kap, és a régi verziót a fogadó fél elutasítja (nem próbálja „értelmezni”).
