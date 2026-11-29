# Projektállapot

Utolsó frissítés: 2026-11-29 · Aktuális mérföldkő: **M1 – lezárva, M2 jóváhagyásra vár**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage**
- [ ] M2 – Frame pipeline
- [ ] M3 – Signal layout
- [ ] M4 – OCR
- [ ] M5 – Rekonstrukció
- [ ] M6 – CLI, keresés, export (benne arculati B7: HTML riport logó)
- [ ] M7 – C# GUI és IPC (benne arculati integráció B1–B6, lásd docs/BRANDING.md)
- [ ] M8 – Benchmark és alpha csomag
- [ ] M9 – Viber/WhatsApp
- [ ] M10 – Opcionális AI (csak külön jóváhagyással, M9 után)

## Jóváhagyások (2026-11-29)

Python 3.13, bootstrap (.venv + pytest/ruff/mypy), `git init`, Tesseract `hun` adat, FFmpeg telepítés, M1 indítása. **Commit nem készült** – külön jóváhagyásra vár.

## Környezet (2026-11-29, `python -m fct_engine doctor` → kilépési kód 0)

| Komponens | Állapot |
| --- | --- |
| Python | 3.13.15 a `.venv`-ben |
| FFmpeg / ffprobe | 9.0.2 essentials (gyan.dev, winget, felhasználói telepítés, PATH-on) |
| Tesseract | 5.5.3, `C:\Program Files\Tesseract-OCR` (PATH-on kívül; a `doctor` megtalálja) |
| Tesseract nyelvek | `eng`, `hun`, `osd` a repón belüli `models/tessdata/` mappában (`FCT_TESSDATA`) |
| Git | repository inicializálva (`main` ág), commit nélkül |

## M1 eredmények

Megvalósítva:

- **Séma** (`0001_initial.sql`): a plan.md 5. szakaszának mind a 16 táblája, a 15. szakasz review-mezőivel (`revision`, review státuszok, `review_events`), FTS5 ékezethű és ékezetfüggetlen indexszel; append-only és változtathatatlansági triggerek.
- **Migrációk**: SHA-256 ellenőrzőösszeg, folytonosság, „túl új séma” felismerése, tranzakciós visszagörgetés.
- **Audit**: hash-lánc (genezis → …), ellenőrzés első hibás sorszámmal.
- **CLI**: `case init`, `ingest` (`--sha512`), `verify` (`--check-source`), mindhez `--json` és `--examiner`.
- **Ingest**: link/junction elutasítás (szülőmappákra is), típus-/méret-/üresség-ellenőrzés, ffprobe (`file:` előtag + `-protocol_whitelist file`), másolás és hash egy menetben, forrás-stabilitás, független újraolvasás, duplikátum-szűrés, atomikus véglegesítés, csak olvasható munkapéldány, minden elutasítás auditálva.
- **Verify**: audit lánc, munkapéldány újra-hash (SHA-512 is), opcionálisan az eredeti forrás; eltérésnél `INVALID` állapot és 3-as kilépési kód.

Elfogadási feltételek:

| Feltétel | Eredmény |
| --- | --- |
| Az eredeti forrás hash-e változatlan | **Teljesül** – unit (`test_source_untouched`) és integrációs teszt (valódi ffmpeg, a teljes folyamat előtt és után hash-elve) |
| A módosítást a verify kimutatja | **Teljesül** – munkapéldány-módosítás, törlés, SHA-512 eltérés, forrásmódosítás, audit manipuláció |

Plan.md M1 tesztlista: ismert hash ✔ · sérült fájl ✔ (valódi ffprobe-bal is) · másolat ✔ · duplikált import ✔ · módosított input ✔ · unicode path ✔ (ékezet + emoji).

## Tesztek (2026-11-29, `scripts\test.ps1` → 0)

| Ellenőrzés | Eredmény |
| --- | --- |
| pytest | **94 sikeres, 1 kihagyva**, 15 subteszt sikeres |
| ↳ kihagyva | `test_symlink_rejected` – szimbolikus link Windowson fejlesztői mód nélkül nem hozható létre. A Windows-specifikus **junction** esetet a `test_junction_parent_rejected` valódi junctionnel lefedi. |
| ↳ integráció | `tests/integration/test_m1_cli.py` valódi ffmpeg 9.0.2 / ffprobe-bal, CLI külön folyamatként – sikeres |
| ruff (D, S, BLE szabályokkal) | hibátlan |
| mypy (strict) | hibátlan, 28 forrásfájl |
| dotnet | kihagyva (nincs `FCT.sln` – M7) |

Dokumentáltság: minden saját Python modul, osztály, függvény és teszt magyar docstringgel; ruff `D` szabályok és a `test_docstrings.py` ellenőrzi. Az SQL migráció fájlfejléccel és táblánkénti magyar kommentekkel.

## Ismert korlátok és kockázatok

- **ACL**: az ügymappa jogosultság-szűkítése (plan.md 5.) még nincs automatizálva – dokumentált nyitott tétel (docs/SECURITY.md).
- **Audit lánc vége**: az utolsó események törlése külső checkpoint nélkül nem észlelhető (dokumentált korlát; a `verify` JSON kimenete tartalmazza a `last_hash`-t a külső rögzítéshez).
- **Forrás-stabilitás** import közben méret+mtime alapú; teljes újra-hash a `verify --check-source`.
- **FFmpeg licenc**: a telepített gyan.dev essentials build GPL-3.0. Fejlesztéshez megfelelő; terjesztés előtt (M8) LGPL buildre váltás vagy licencdöntés szükséges.
- A hálózati meghajtó felismerése Windows meghajtótípus alapján történik; ott WAL helyett DELETE naplómód.
- Python 3.14 alatt az M2-es képfeldolgozó csomagok elérhetősége továbbra is ellenőrizendő (a .venv 3.13).

## Következő lépés

M2 (Frame pipeline) – **csak jóváhagyás után.** Előtte javasolt: az M0+M1 állapot első commitja (jóváhagyással).
