# Biztonság

Állapot: M4. Forrás: plan.md 1., 3. és 8. szakasz.

## Követelmények és megvalósítási állapot

| Követelmény | Állapot |
| --- | --- |
| Külső program indítása shell nélkül, argumentumlistával, időkorláttal | Megvalósítva: `doctor` (15 s), ffprobe az ingestben (120 s), stdin lezárva |
| FFmpeg/ffprobe csak fájl bemenet, hálózati protokoll tiltása | ffprobe: `file:` előtag + `-protocol_whitelist file`. Dekódolás (M2): a PyAV Python fájlobjektumot kap, nem útvonalat, így semmilyen protokoll nem nyitható. |
| Rosszindulatú / túl nagy média korlátozása | Méretkorlát (64 GiB), üres fájl tiltás, ffprobe időkorlát (M1). Dekódolás (M2): streamelt, a memória a hossztól független (mérve: 10 s → 65,0 MiB, 60 s → 66,6 MiB); sérült csomag, sérült képkocka és csonkolás kontrolláltan PARTIAL. **Nyitott:** felbontás-/képkockaszám-felső korlát és dekódolási időkorlát (M8 előtt). |
| Származtatott fájlok integritása | A layout-lépés minden képkocka-PNG hash-ét használat előtt ellenőrzi (eltérés: feladat FAILED); a verify a képkockákat és a buborék-kivágásokat is ellenőrzi. |
| Symlink/junction elleni védelem | Megvalósítva az ingestben (a fájl és minden szülőmappa) és az ügymappára; junction valódi teszttel |
| Útvonalbejárás | A munkapéldány és a képkocka-PNG neve UUID-ból képződik; a profilnév csak `[a-z0-9-]` lehet. Export (M6): a célmappa és szülői nem lehetnek linkek; a `verify-export` csak a manifest melletti egyszerű fájlnevet fogad el |
| Felülírás elleni védelem | Ügy nem hozható létre nem üres mappában; a másolat kizárólagos létrehozással (`xb`) készül. Export (M6): létező kimenet esetén megtagadva, kizárólagos létrehozás |
| Nincs vak `except Exception` | ruff `BLE`; a CLI határán csak konkrét típusok (`FctError`, `sqlite3.Error`, `OSError`, `KeyboardInterrupt`) |
| SQL injection | Paraméterezett lekérdezések; az egyetlen literálos SQL a migrációs verziórekord, kizárólag mintával ellenőrzött belső értékekkel |
| Nincs telemetria, auto-download, cloud OCR | Nincs hálózati kód a motorban (ADR 0003) |
| Nincs hallgatózó port az MVP-ben | Nincs szerverkomponens |
| Log nem tartalmaz chat szöveget | Az audit/hiba részletek csak fájlnevet, útvonalat, hash-t, hibakódot tartalmaznak |
| Ügyadat ACL-lel védett mappában | **Nyitott:** automatikus ACL-szűkítés még nincs. Addig az ügymappát a felhasználónak kell védett helyre tennie. Javasolt megvalósítás: M7 (GUI ügy-létrehozás) vagy külön jóváhagyott lépés. |
| HTML export escape-elve, külső JS/font/CDN nélkül; CSV formula injection védelem | **Kész (M6)**: escape, CSP `default-src 'none'`, beágyazott logó; CSV `'` előtag. Lásd docs/EXPORT.md |
| OCR szöveg soha nem futtatható adat; LLM-nél untrusted data | M4: az OCR-szöveg csak tárolt adat (paraméterezett SQL, JSON); semmilyen értelmezés vagy végrehajtás nem történik. M10: a modell kimenete is csak tárolt javaslat. Nincs eszközhívás, a prompt rögzített, a kimenet nem kerül vissza a modellbe, és semmit nem módosít automatikusan. |
| AI-futtató elérése (M10) | Csak loopback cím, proxy és átirányítás tiltva, méret- és időkorlát; modell-letöltés nincs; a modell lenyomata minden javaslatnál rögzül (ADR 0004). |
| OCR-motor biztonságos hívása | M4: Tesseract shell nélkül, argumentumlistával, 60 s időkorláttal; a kép a stdin-en érkezik (nincs fájlnév-értelmezés); a nyelvkód szigorú mintával ellenőrzött (parancssorba kerül); egy szálon fut (`OMP_THREAD_LIMIT=1`), a párhuzamosítás korlátos. |
| Modell-integritás | M4: a használt nyelvi modellek SHA-256 lenyomata minden kísérlethez rögzül; a profil rögzítheti (pin) – eltérésnél a feladat el sem indul. A sérült modellfájl miatti **csendes nyelvkiesést** (a Tesseract 0-s kóddal, a nyelv nélkül fut tovább) a hibakimenet figyelése strukturált hibává alakítja. |
| Függőségi licenc/SBOM, modellhash, offline csomag ellenőrzés | M8 (FFmpeg GPL build-ről lásd DEPENDENCIES.md) |

## Fejlesztői szabályok

- Nincs globális telepítés, adminisztrátori parancs vagy execution policy módosítás. A `hun` nyelvi adat ezért nem a `Program Files` alá került, hanem a repón belüli, Gitből kizárt `models/tessdata/` mappába.
- A szkriptek és VS Code taskok `process` típusúak, nem kérnek policy-módosítást. Ha a gépen a PowerShell szkriptfuttatás tiltott, a szkript a felhasználó döntése szerint egyszeri, folyamatszintű kapcsolóval indítható (`powershell -ExecutionPolicy Bypass -File scripts\test.ps1`); ez nem módosítja a rendszerbeállítást.
- Titok és ügyadat nem kerülhet példákba, tesztekbe vagy logba; a tesztek kizárólag generált adatot használnak.
