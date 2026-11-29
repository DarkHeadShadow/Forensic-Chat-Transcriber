# Projektállapot

Utolsó frissítés: 2026-11-29 · Aktuális mérföldkő: **M3 – lezárva (szintetikus validációval), M4 jóváhagyásra vár**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage** (commit `f6d199a`)
- [x] **M2 – Frame pipeline** (commit `11456be`)
- [x] **M3 – Signal layout** (még nincs commitolva; valódi Signal-felvételen nem validált, lásd lent)
- [ ] M4 – OCR
- [ ] M5 – Rekonstrukció
- [ ] M6 – CLI, keresés, export (benne arculati B7: HTML riport logó)
- [ ] M7 – C# GUI és IPC (benne arculati integráció B1–B6, lásd docs/BRANDING.md)
- [ ] M8 – Benchmark és alpha csomag
- [ ] M9 – Viber/WhatsApp
- [ ] M10 – Opcionális AI (csak külön jóváhagyással, M9 után)

## M3 eredmények

Részletek, algoritmus, mérések és korlátok: [docs/LAYOUT.md](docs/LAYOUT.md); profil: [profiles/signal/README.md](profiles/signal/README.md).

- `signal-android` layout-adapter, világos és sötét témára. Felismeri:
  - a fejlécet, a nézetablakot és a beviteli sávot;
  - a buborékokat, irányukkal és csonkoltságukkal;
  - a buborékok alrégióit: szövegsorok, idézet (alrégió, nem önálló üzenet), lábléc, feladócímke, reakció, csatolmány, avatar;
  - a dátumelválasztókat.
- Generikus adapter: nem talál ki buborékot, `generic` állapotot és figyelmeztetést ad.
- `process --profile signal-android`: a képkocka-lépés után a layout-feladat is lefut (idempotens, `--resume`, megszakítható). A képkocka-PNG hash-ét használat előtt ellenőrzi. Eredmény: `frame_layouts`, `observations` (kivágott PNG + hash), `layout_regions` (`0003` migráció).
- `verify`: a buborék-kivágásokat is ellenőrzi.
- Profilrendszer (`profile.py`): kiválasztás + adapter + layout-beállítás egy fájlban, szigorú betöltéssel.
- Közös feladat-életciklus (`jobs.py`); a képkocka-lépés is erre épül.
- Kiválasztás-ROI (`roi_top_frac`/`roi_bottom_frac`): Signalnál a nem görgő fejléc és beviteli sáv kimarad. A valós átfedés így 0,38–0,40 helyett 0,52 (cél: 0,5).
- Mérő modul (`layout/evaluate.py`): bbox/irány/csonkoltság/alrégió számláló és nevező, az M8 benchmarkhoz is.

Elfogadási feltételek (plan.md M3):

| Feltétel | Eredmény |
| --- | --- |
| Annotált fixture-ökön bbox/irány mérés | **Teljesül szintetikus mintán.** 72 képernyő: 402/402 buborék, 0 téves, átlagos IoU 0,989, irány és csonkoltság 402/402. Tömörített videóból (128 képkocka): 700/700, 0 téves, irány 700/700, csonkoltság 699/700. |
| Az `unsupported` állapot nem hamis pozitív | **Teljesül:** 7 idegen felület (zaj, színsáv, dokumentum, beállítás-lista, buborék nélküli lista, tapétás chat, fénykép) mind `unsupported`, 0 buborék; fekvő tájolás `unsupported`. |

Tesztlista: több felbontás ✔ (720/1080/1440) · betűméret ✔ (0,85/1,0/1,3) · csoport ✔ (avatar, feladócímke) · ismeretlen felület ✔.

### ⚠ A legfontosabb korlát

**Valódi Signal-felvételen nem validált.** A tesztadat nyilvános képernyőképek alapján közelített, szintetikus felület. A felismerő és a generátor ugyanarra a modellre épül, ezért a fenti számok felső becslések. Jogszerűen anonimizált vagy erre a célra, mesterségesen készített valódi Signal-felvételek nélkül a valós pontosság nem állítható.

### Fejlesztés közben talált és javított hibák (a mérések alapján)

1. Háttérbecslés: nagy betűméretnél a kék buborék lett a „háttér”. Javítás: a szélső margósávokból becsül.
2. A „háttérarány” próba sűrű chatnél hamisan `unsupported`-ot adott. Javítás: a margósávok egyszínűségét vizsgálja.
3. A morfológiai zárás a reakció-pirulát a buborékba olvasztotta. Javítás: kontúr-alapú lyukkitöltés.
4. Az élsimított buborékszél hamis szövegsávot adott; az OpenCV-erózió a kivágás szélén nem erodált. Javítás: befelé erodált belső terület, külső háttér-feltételezéssel.
5. A sűrű bekezdést hamisan csatolmánynak vette. Javítás: alrégió-keresés zárás nélkül.
6. A lábléc csak magasság alapján hibás volt. Javítás: pozíció alapú (jobbra zárt) szabály.
7. Tömörített videón egy levágott buborék reakció-pirulája buboréknak, a buborékél gyűrűzése reakciónak látszott. Javítás: reakciónyi elem nem buborék, és a buborékél környezete kimarad a reakciókeresésből.
8. Pontosítás egy korábbi állításomhoz: a nem görgő fejléc miatti átfedés-torzulás **nem** okozott elmaradt hiányt (a próbavideón mindkét profil jelezte), csak pontatlan átfedést; ezt a ROI javítja.

## Tesztek (2026-11-29, `scripts\test.ps1` → 0)

| Ellenőrzés | Eredmény |
| --- | --- |
| pytest | **193 sikeres, 1 kihagyva** (194 teszt), 15 subteszt |
| ↳ kihagyva | `test_symlink_rejected` (fejlesztői mód nélkül nem hozható létre link; a junctiont a `test_junction_parent_rejected` lefedi) |
| ↳ M3 egységtesztek | `test_layout_signal.py` (18 képernyős mátrix, idézet, idegen felületek, fekvő kép, generikus adapter, konfiguráció, IoU), `test_profile.py` |
| ↳ M3 integráció | `test_m3_layout.py`: x264-kódolt csoportos, sötét témájú felvételen teljes `process`, pontosság tömörítés után, kivágás == képkocka-terület, idempotencia, módosított képkocka → FAILED, verify a kivágásra, generikus profil |
| ruff (D, S, BLE) | hibátlan |
| mypy (strict) | hibátlan, 42 forrásfájl |
| dotnet | kihagyva (nincs `FCT.sln` – M7) |

Dokumentáltság: minden új modul magyar fejléccel, minden függvény/osztály/teszt magyar docstringgel; az SQL migráció táblánként kommentezve; a profil JSON-okhoz kísérő leírás (`profiles/*/README.md`); algoritmus, mérések és korlátok: `docs/LAYOUT.md`.

## Ismert korlátok és kockázatok

- **Valódi felületen nem validált** (lásd fent). Ez az M4 (OCR) előtt is kockázat: az OCR a layout régióira épül.
- Nem támogatott: tapéta, színátmenetes buborék, fekvő tájolás, kijelzőfotó, nem teljes képernyős kivágás.
- 10 dp alatti buborékszelet és 18 dp alatti csatolmány-csík nem ismerhető fel; levágott avatar nem jelölt.
- Tömörítés után kis maradék hibák (4 téves feladócímke, 2 téves avatar) – valódi adaton újramérendő.
- Automatikus profilfelismerés nincs.
- Korábbi mérföldkövekből: ACL, audit lánc vége, dekódolási limitek, licencek (FFmpeg GPL build, PyAV beépített FFmpeg) – nyitott, dokumentált.

## Következő lépés

M4 (OCR) – **csak jóváhagyás után.** Előtte javasolt:

1. az M3 commitja (jóváhagyással);
2. döntés a valódi Signal-mintákról: van-e jogszerűen felhasználható, anonimizált, vagy erre a célra mesterségesen rögzített Signal-felvétel a validációhoz.
