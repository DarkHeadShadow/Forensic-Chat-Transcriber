# Architektúra

Állapot: M0 vázlat. A részletek mérföldkövenként bővülnek.

## Rétegek

```text
┌──────────────────────────────┐      JSON Lines (stdin/stdout, UTF-8)      ┌──────────────────────────────┐
│  FCT.UI (C# WPF, MVVM)       │  ───────────────────────────────────────▶  │  fct_engine (Python worker)  │
│  FCT.Core / FCT.Data         │  ◀───────────────────────────────────────  │  cli · ipc · review          │
│  csak read-only SQLite       │        stderr: csak diagnosztika           │  evidence · video · selection│
└──────────────────────────────┘                                             │  layout · ocr · reconstruction│
               │ read-only                                                   │  storage · export            │
               ▼                                                             └──────────────┬───────────────┘
        <ügymappa>/db/case.sqlite  ◀──────────── egyetlen író ──────────────────────────────┘
```

- **C# WPF (.NET 10):** ügykezelés, feladatvezérlés, keresés, review felület. Nem ír SQL-t.
- **Python worker (`fct_engine`):** minden feldolgozás és minden adatbázis-írás.
- **Döntések:** [ADR 0001 – IPC](adr/0001-ipc.md), [ADR 0002 – tárolás](adr/0002-storage.md), [ADR 0003 – offline](adr/0003-offline.md).

## Python alcsomagok és mérföldkövek

| Alcsomag | Felelősség | Mérföldkő |
| --- | --- | --- |
| `cli` | CLI parancsok, kilépési kódok, `doctor` | M0 (doctor), M6 (többi) |
| `evidence` | read-only ingest, streaming hash, verify | M1 |
| `storage` | SQLite séma, migrációk, audit hash-lánc, FTS5 | M1 |
| `video` | ffprobe, PTS-helyes dekódolás, VFR, forgatás | M2 |
| `selection` | adaptív képkocka-kiválasztás, coverage gap | M2 |
| `layout` | messenger profil adapterek (Signal Android) | M3 |
| `ocr` | `OcrEngine` protokoll, Tesseract adapter | M4 |
| `reconstruction` | szekvenciaillesztés, partial merge, gaps | M5 |
| `review` | kézi javítás műveleti API, munkaváltozat, javítás-átvitel, keresés | M6 |
| `export` | JSON/CSV/TXT/HTML, manifest | M6 |
| `ipc` | JSON Lines worker protokoll és kiszolgáló | M7 |

## Működő elemek (M0–M1)

- `python -m fct_engine doctor [--json]` – környezetfelmérés (Python, FFmpeg, ffprobe, Tesseract + `hun`/`eng`, `FCT_TESSDATA`). Kilépés: 0 = rendben, 5 = hiányzó komponens.
- Külső program keresési sorrendje (`external_tools.py`): `FCT_<NÉV>` környezeti változó → PATH → ismert Windows telepítési hely. Hibás explicit beállításnál nincs csendes visszaesés.
- `case init` / `ingest` / `verify` (M1) – lásd lent.

Közös modulok: `errors.py` (strukturált hibák: `code`, magyar `message`, `details`, kilépési kód), `timestamps.py` (UTC ISO 8601), `external_tools.py`.

## M1: bizonyíték-import folyamat

```text
forrás (read-only)
  │ 1. útvonal-ellenőrzés: link/junction (szülőmappákra is), típus, üres, méretkorlát
  │ 2. ffprobe a forráson  (file: előtag, -protocol_whitelist file, időkorlát)
  │ 3. másolás + SHA-256/512 egy menetben → <ügy>/tmp/<uuid>.part  (kizárólagos létrehozás, fsync)
  │ 4. forrás-stabilitás: méret + mtime előtte/utána
  │ 5. másolat független újra-hash-elése, egyeztetés
  │ 6. duplikátum (azonos SHA-256 az ügyben) → meglévő azonosító, audit „ingest_duplicate”
  │ 7. os.replace → <ügy>/evidence/<uuid>.<ext>, csak olvasható attribútum
  ▼ 8. evidence rekord + audit „ingest” egy tranzakcióban (hiba → a másolat törlődik)
```

Minden elutasítás „ingest_rejected” audit eseményt kap (hibakóddal, tartalom nélkül).

A `verify` sorrendje: audit lánc ellenőrzése → munkapéldányok teljes újra-hash-elése → (opcionálisan) eredeti forrás → állapotfrissítés (`VALID`/`INVALID`) és „verify” audit esemény egy tranzakcióban.

## M2: képkocka-feldolgozás

`process --evidence-id … --profile generic`: dekódolás (PyAV, fájlobjektumon át), folytonosság-figyelés, adaptív kiválasztás, PNG-mentés hash-sel, lefedettségi és integritási gapek. Feladatként fut (`jobs`), idempotens, megszakítható, `--resume`-mal újraindítható; a végén a bizonyíték hash-ét újraellenőrzi. Részletek, példák, határesetek és kalibrációs mérések: [FRAME_SELECTION.md](FRAME_SELECTION.md).

Új modulok: `video/decoder.py`, `video/continuity.py`, `video/frame_store.py` (PNG és crop), `video/pipeline.py`, `selection/config.py`, `selection/metrics.py`, `selection/selector.py`. Új migráció: `0002_gap_job_link.sql` (gap ↔ feladat).

## M3: layout-felismerés

A `process` a képkocka-lépés után a profil layout-adapterét futtatja a kiválasztott képkockákon. Külön `layout` feladat, saját idempotencia-kulccsal (layout-beállítás + felhasznált képkocka-feladat). A képkocka-PNG hash-ét használat előtt ellenőrzi. Eredmény: `frame_layouts`, buborékonként `observations` (kivágott PNG + hash), alrégiók a `layout_regions` táblában (`0003` migráció). Részletek, mérések és korlátok: [LAYOUT.md](LAYOUT.md).

Új modulok:

- `profile.py`: profilbetöltés (kiválasztás + adapter);
- `jobs.py`: közös feladat-életciklus, a képkocka-lépés is ezt használja;
- `layout/model.py`, `layout/signal_android.py`, `layout/generic.py`, `layout/evaluate.py` (mérés annotált mintán), `layout/pipeline.py`.

## M4: OCR

A `process` a layout után OCR-feladatot futtat a buborék-alrégiókon: törzs (a szövegsorok uniója), feladócímke, lábléc, idézet. Motor: Tesseract (CLI, stdin, TSV), semleges `OcrEngine` interfészen át.

- Régiónként a profilban megadott előfeldolgozási változatok futnak; mindegyik kísérlet megmarad (`ocr_attempts`, append-only), a kiválasztott jelölt.
- Jelzések: üres, alacsony bizonyosság, bizonytalan szó, piktogram (emoji), motorhiba.
- A nyers szöveget soha nem javítjuk.

Részletek és mérések: [OCR.md](OCR.md).

Új modulok: `ocr/engine.py`, `ocr/tesseract.py`, `ocr/preprocess.py`, `ocr/metrics.py`, `ocr/config.py`, `ocr/pipeline.py`; benchmark: `benchmark/run_ocr_benchmark.py`; migráció: `0004_ocr_attempts.sql`.

## M5: Rekonstrukció

A `process` az OCR után rekonstrukciós feladatot futtat. A kiválasztott képkockák elemsorait (buborékok és dátumelválasztók) eltolás-kereséssel illeszti egymáshoz. Egy eltolás érvényességének feltételei:

- tartalmi összeférhetőség;
- egységes görgetés;
- láthatósági ellentmondás hiánya.

A szöveg önmagában nem von össze; a kétértelmű eset review-jelzést kap. Folytonosság nélkül (vágás, M2-hiány, nem támogatott felület, sikertelen illesztés) új szegmens nyílik.

- `reconstruction/align.py`: tiszta algoritmus, adatbázis nélkül, egységtesztelhető.
- `reconstruction/pipeline.py`: betöltés (observations + kiválasztott OCR + `region_ocr`), tárolás (`conversations`, `messages`, `message_sources`, `gaps`, FTS), idempotencia.
- Migráció: `0005_reconstruction.sql`.

Részletek, példák és határesetek: [RECONSTRUCTION.md](RECONSTRUCTION.md).

## M6: Review, keresés, export

- **Review** (`review/service.py`): kilenc művelet optimistic concurrency-vel; egy tranzakcióban frissül az üzenet, a review esemény, az FTS index és az audit. A nyers adat és a forráskapcsolat nem törölhető. Részletek: [REVIEW.md](REVIEW.md).
- **Munkaváltozat** (`active_reconstruction`): bizonyítékonként az aktív rekonstrukció.
  - Új rekonstrukció átveszi a korábbi kézi döntéseket (`review/carryover.py`); ütközésnél review-jelzést tesz rájuk.
- **Keresés** (`review/search.py`): FTS5, ékezethűen és ékezet nélkül, operátor-injekció ellen védve.
- **Export** (`export/`): pillanatkép egy olvasási tranzakcióban, integritás-ellenőrzéssel → JSON/CSV/TXT/HTML → SHA-256 manifest → `exports` napló + audit. Részletek: [EXPORT.md](EXPORT.md).
- CLI: `review …`, `search`, `export`, `verify-export`. Migráció: `0006_review.sql`.

## M7: Grafikus felület és IPC

- **Python worker** (`ipc/worker.py`): a GUI háttérfolyamata, az ügyadatbázis egyetlen írója. JSON Lines a stdin/stdout-on (ADR 0001), háttérfeladat progress-szel és megszakítással, heartbeat. A feldolgozási lánc közös a CLI-vel (`process.py`).
- **C#** (`src/desktop/FCT.sln`, NuGet nélkül):
  - `FCT.Core`: IPC kliens, nézetmodellek, platformfüggetlen;
  - `FCT.UI`: WPF `FCT.exe`;
  - `FCT.Tests`: saját futtató, UI Automation smoke teszttel.
- A GUI SQL-t nem futtat. Fájlt csak olvasásra nyit meg (képkocka, kivágás, videó), zárolás nélkül.

Részletek: [DESKTOP.md](DESKTOP.md).

## Ügyadatbázis

Séma: `src/engine/fct_engine/storage/sql/0001_initial.sql` (táblánként magyar kommentekkel). Lényeges invariánsok:

- `observations`, `ocr_attempts`, `review_events`, `audit_events`: append-only (trigger).
- `evidence`: nem törölhető; azonosító mezői (hash, méret, név, útvonal, ffprobe JSON) nem módosíthatók, csak `integrity_status` és `last_verified_utc`.
- `messages.revision` + `review_events.revision_before/after` (+1): az M5–M6 optimistic concurrency alapja.
- FTS5: `messages_fts` (ékezethű) és `messages_fts_folded` (ékezetfüggetlen) – mindkettő tesztelve.
- Migráció: számozott, SHA-256 ellenőrzőösszeggel; megváltozott alkalmazott migráció → integritási hiba; ismeretlen újabb séma → leállás.
