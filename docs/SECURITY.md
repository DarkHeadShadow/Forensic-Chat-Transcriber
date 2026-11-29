# Biztonság

Állapot: M1. Forrás: plan.md 1., 3. és 8. szakasz.

## Követelmények és megvalósítási állapot

| Követelmény | Állapot |
| --- | --- |
| Külső program indítása shell nélkül, argumentumlistával, időkorláttal | Megvalósítva: `doctor` (15 s), ffprobe az ingestben (120 s), stdin lezárva |
| FFmpeg/ffprobe csak fájl bemenet, hálózati protokoll tiltása | ffprobe: megvalósítva (`file:` előtag + `-protocol_whitelist file`); dekódolás: M2 |
| Rosszindulatú / túl nagy média korlátozása | Méretkorlát (alapértelmezés 64 GiB), üres fájl tiltás, ffprobe időkorlát (M1); dekódolási limitek M2 |
| Symlink/junction elleni védelem | Megvalósítva az ingestben (a fájl és minden szülőmappa) és az ügymappára; junction valódi teszttel |
| Útvonalbejárás | A munkapéldány neve `<uuid>.<kiterjesztés>`, a forrásnév nem befolyásolja; export: M6 |
| Felülírás elleni védelem | Ügy nem hozható létre nem üres mappában; a másolat kizárólagos létrehozással (`xb`) készül; export: M6 |
| Nincs vak `except Exception` | ruff `BLE`; a CLI határán csak konkrét típusok (`FctError`, `sqlite3.Error`, `OSError`, `KeyboardInterrupt`) |
| SQL injection | Paraméterezett lekérdezések; az egyetlen literálos SQL a migrációs verziórekord, kizárólag mintával ellenőrzött belső értékekkel |
| Nincs telemetria, auto-download, cloud OCR | Nincs hálózati kód a motorban (ADR 0003) |
| Nincs hallgatózó port az MVP-ben | Nincs szerverkomponens |
| Log nem tartalmaz chat szöveget | Az audit/hiba részletek csak fájlnevet, útvonalat, hash-t, hibakódot tartalmaznak |
| Ügyadat ACL-lel védett mappában | **Nyitott:** automatikus ACL-szűkítés még nincs. Addig az ügymappát a felhasználónak kell védett helyre tennie. Javasolt megvalósítás: M7 (GUI ügy-létrehozás) vagy külön jóváhagyott lépés. |
| HTML export escape-elve, külső JS/font/CDN nélkül; CSV formula injection védelem | M6 |
| OCR szöveg soha nem futtatható adat; LLM-nél untrusted data | M4, M10 |
| Függőségi licenc/SBOM, modellhash, offline csomag ellenőrzés | M8 (FFmpeg GPL build-ről lásd DEPENDENCIES.md) |

## Fejlesztői szabályok

- Nincs globális telepítés, adminisztrátori parancs vagy execution policy módosítás. A `hun` nyelvi adat ezért nem a `Program Files` alá került, hanem a repón belüli, Gitből kizárt `models/tessdata/` mappába.
- A szkriptek és VS Code taskok `process` típusúak, nem kérnek policy-módosítást. Ha a gépen a PowerShell szkriptfuttatás tiltott, a szkript a felhasználó döntése szerint egyszeri, folyamatszintű kapcsolóval indítható (`powershell -ExecutionPolicy Bypass -File scripts\test.ps1`); ez nem módosítja a rendszerbeállítást.
- Titok és ügyadat nem kerülhet példákba, tesztekbe vagy logba; a tesztek kizárólag generált adatot használnak.
