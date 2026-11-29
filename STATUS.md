# Projektállapot

Utolsó frissítés: 2026-11-29 · Aktuális mérföldkő: **M2 – lezárva, M3 jóváhagyásra vár**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage** (commit `f6d199a`)
- [x] **M2 – Frame pipeline** (még nincs commitolva)
- [ ] M3 – Signal layout
- [ ] M4 – OCR
- [ ] M5 – Rekonstrukció
- [ ] M6 – CLI, keresés, export (benne arculati B7: HTML riport logó)
- [ ] M7 – C# GUI és IPC (benne arculati integráció B1–B6, lásd docs/BRANDING.md)
- [ ] M8 – Benchmark és alpha csomag
- [ ] M9 – Viber/WhatsApp
- [ ] M10 – Opcionális AI (csak külön jóváhagyással, M9 után)

## Környezet

| Komponens | Állapot |
| --- | --- |
| Python | 3.13.15 a `.venv`-ben |
| Futásidejű csomagok (M2) | PyAV 19.0.2, NumPy 2.5.5, OpenCV-headless 5.1.0.95 (a `.venv`-be telepítve, lockfile frissítve) |
| FFmpeg / ffprobe | 9.0.2 essentials (gyan.dev, felhasználói telepítés) – ingest/ffprobe és tesztvideó-generálás |
| Tesseract | 5.5.3, nyelvek: `eng`, `hun`, `osd` (`models/tessdata`, `FCT_TESSDATA`) |

## M2 eredmények

Részletes leírás, példák, határesetek és kalibrációs mérések: [docs/FRAME_SELECTION.md](docs/FRAME_SELECTION.md).

- **Dekódolás**: PyAV, fájlobjektumon át (protokoll nélkül), PTS + time_base pontos törtaritmetikával, forgatás, VFR, legnagyobb felbontású stream.
- **Kiválasztás**: összegzett, képkockánkénti eltoláskövetés (fél képen túli görgetés is pontos), globális + **helyi (cellánkénti)** változásmérés, élesség-kapu, vágás / folytonossági szakadás megkülönböztetése, `final_frame`.
- **Hiányjelölés**: tartalmi (`blur`, `fast_motion`) és integritási (`decode_error`, `corrupt_frame`, `timestamp_jump`, `stream_ended_early`) gapek, feladathoz kötve (`0002` migráció).
- **Feladatkezelés**: idempotens (bizonyíték + pipeline + konfiguráció hash), megszakítás → `CANCELLED`, újraindítás csak `--resume`-mal, záró hash-ellenőrzés (eltérés → bizonyíték `INVALID`), atomikus véglegesítés.
- **Crop**: bbox-ellenőrzött, önálló másolatú kivágás + PNG/hash (M3 használja).
- **Verify**: a mentett képkocka-PNG-ket is ellenőrzi.
- **CLI**: `process --evidence-id … --profile generic [--resume] [--stream-index] [--device cpu] [--json]`; kilépés 0 / 5 (PARTIAL).

Elfogadási feltételek:

| Feltétel | Eredmény |
| --- | --- |
| Minden mentett képkocka visszakereshető | **Teljesül**: a PNG megvan, a hash egyezik, csak olvasható, és az újradekódolt képkocka (`decode_index`) pixelre azonos vele; PTS és pozíció egyezik |
| A gapek jelöltek | **Teljesül**: gyors görgetés, homály, sérült és csonkolt videó; vágásnál nincs hamis gap |
| A RAM nem nő lineárisan a videó hosszával | **Teljesül**: csúcs-munkakészlet 10 s / 300 képkocka → **65,0 MiB**, 60 s / 1800 képkocka → **66,6 MiB** |

Plan.md M2 tesztlista: szintetikus CFR ✔ / VFR ✔ (PTS egyezik az ffprobe-bal) · gyors görgetés ✔ · homály ✔ · vágás ✔ · sérült videó ✔ (+ csonkolt) · forgatás ✔ (pixelpontos az FFmpeg-hez képest).

### Fejlesztés közben talált és javított hibák (a mérések alapján)

1. A túl gyors görgetést az első változat vágásnak minősítette, ezért **nem jelzett hiányt**. Javítva hisztogram-alapú megkülönböztetéssel; kétes esetben konzervatív gap.
2. Görgetés közben véget érő felvételnél az utolsó tartalom **kimaradt**. Javítva: `final_frame`.
3. A helyben változó tartalom (animáció) „mozgásnak” minősült, ezért ilyen szakaszban **semmi nem került kiválasztásra**. Javítva: mozgás csak hitelesen mért elmozdulásnál.
4. A globális különbség **vak** egy reakció vagy időbélyeg megjelenésére (0,0005, a zaj alatt). Javítva helyi, cellánkénti méréssel (reakció 0,21, zaj ≤ 0,0054).
5. A középen sérült MKV **SUCCEEDED** lett: a dekóder egy képkockát jelölt sérültnek, majd 1,07 s-ot csendben kihagyott, és a sérült szomszéd miatt hamis „vágás” jött ki. Javítva: minden sérült képkocka gap + PARTIAL, sérült szomszéd mellett nincs vágás-besorolás, CFR időbélyeg-ugrás felismerése.
6. Két teszt **üresen teljesült**: a 2 kép/s korlát tesztje kiválasztás nélkül, a memóriateszt hibás ctypes-hívás miatt 0 MiB-ot mért. Mindkettő javítva, és józansági feltételt kapott (minimális kiválasztásszám, illetve értelmes memóriaérték).

## Tesztek (2026-11-29, `scripts\test.ps1` → 0)

| Ellenőrzés | Eredmény |
| --- | --- |
| pytest | **159 sikeres, 1 kihagyva** (160 teszt), 15 subteszt |
| ↳ kihagyva | `test_symlink_rejected`: szimbolikus link fejlesztői mód nélkül nem hozható létre; a junction esetet a `test_junction_parent_rejected` lefedi |
| ↳ M2 egységtesztek | konfiguráció/profil, metrikák, PNG/crop, kiválasztó (11 forgatókönyv), folytonosság-figyelő |
| ↳ M2 integráció | `tests/integration/test_m2_frames.py`: 18 teszt valódi x264-kódolású videókon (PTS, forgatás, end-to-end, gapek, sérült/csonkolt, állókép, idempotencia, megszakítás + resume, záró hash, verify, CLI, memória) |
| ruff (D, S, BLE) | hibátlan |
| mypy (strict) | hibátlan, 35 forrásfájl |
| dotnet | kihagyva (nincs `FCT.sln` – M7) |

Dokumentáltság: minden új modul magyar fejléccel, minden függvény/osztály/teszt magyar docstringgel (ruff `D` + `test_docstrings.py`). A profil JSON-hoz kísérő leírás készült (`profiles/generic/README.md`), az algoritmushoz példák és határesetek (`docs/FRAME_SELECTION.md`).

## Ismert korlátok és kockázatok

- **Kalibráció**: a küszöbök szintetikus videókon mértek; valós felvételeken (M8 benchmark) újra kell hangolni.
- **Azonos témájú chatváltás** gapként jelenik meg (nem vágásként). Ez szándékosan konzervatív.
- **Dekódolási limitek**: felbontás-, képkockaszám- és időkorlát még nincs (M8 előtt).
- **PyAV beépített FFmpeg-licence** ellenőrizendő (M8); a rendszer FFmpeg GPL buildje csak fejlesztői eszköz.
- **ACL**, **audit lánc vége**: lásd M1 (nyitott, dokumentált).
- `--resume` elölről dolgozik; checkpointolt folytatás nincs.

## Következő lépés

M3 (Signal layout) – **csak jóváhagyás után.** Előtte javasolt: az M2 commitja (jóváhagyással).
