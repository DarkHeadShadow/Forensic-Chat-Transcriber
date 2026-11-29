# Projektállapot

Utolsó frissítés: 2026-11-29 · Aktuális mérföldkő: **M4 – lezárva; M5 (jóváhagyva, 2026-11-29) folyamatban**

## Mérföldkő-checklist

- [x] **M0 – Felmérés és scaffolding**
- [x] **M1 – Evidence és storage** (commit `f6d199a`)
- [x] **M2 – Frame pipeline** (commit `11456be`)
- [x] **M3 – Signal layout** (commit `cf8ab90`; valódi Signal-felvételen nem validált, lásd lent)
- [x] **M4 – OCR** (commit `72efc15` + PaddleOCR-összevetés, még nincs commitolva)
- [ ] M5 – Rekonstrukció
- [ ] M6 – CLI, keresés, export (benne arculati B7: HTML riport logó)
- [ ] M7 – C# GUI és IPC (benne arculati integráció B1–B6, lásd docs/BRANDING.md)
- [ ] M8 – Benchmark és alpha csomag
- [ ] M9 – Viber/WhatsApp
- [ ] M10 – Opcionális AI (csak külön jóváhagyással, M9 után)

## M4 eredmények

Részletek, mérések és korlátok: [docs/OCR.md](docs/OCR.md); benchmark-jelentés: [benchmark/reports/ocr-2026-11-29.md](benchmark/reports/ocr-2026-11-29.md).

- Semleges `OcrEngine` interfész; **Tesseract 5.5.3** (LSTM, `hun+eng`, `tessdata_fast`) mint baseline.
- Előfeldolgozás (az eredeti kivágás változatlan): polaritás-normalizálás, kontrasztnyújtás, háttérszínű keret; összehasonlító változatok; **emoji/piktogram letakarása és jelölése** (nincs kitalált karakter).
- OCR-feladat a layout buborék-alrégióin (törzs, feladó, lábléc, idézet).
  - Minden kísérlet megmarad (append-only), modell-lenyomattal, beállítással és a származtatott kép lenyomatával.
  - Szódobozok a képkocka koordinátáiban.
  - Review-jelzések: üres, alacsony bizonyosság, bizonytalan szó, piktogram, motorhiba.
- CLI: `process` → képkocka + layout + OCR; `--lang hun,eng`, `--ocr-engine tesseract`.
- Benchmark-futtató és jelentés (CER/WER nyers és normalizált, kategóriánként, ékezet, kitalált szöveg, idő, csúcsmemória).

Elfogadási feltételek (plan.md M4):

| Feltétel | Eredmény |
| --- | --- |
| Motorverziók és hash-ek | Minden kísérletnél rögzítve; a profil rögzíti az elvárt modell-lenyomatot. |
| HU ékezetes minták | 1800 mintás benchmark, alapértelmezett `gray_norm`: **CER 0,40%** (normalizálva 0,19%), **ékezet 6015/6030**. Végponttól végpontig (magyar Signal-szerű videó): törzs 9/9, lábléc 9/9, feladó 5/5 pontos, ékezet 64/64. |
| Offline futás | Helyi motor és nyelvi adat, hálózati kód nincs; hálózat nélküli gépen ellenőrzés: M8. |
| Hibás modell kezelése | Hiányzó nyelv, sérült modell, eltérő lenyomat – strukturált hiba, valódi Tesseracttal tesztelve. |
| Motorok összevetése | **Kész:** Tesseract és PaddleOCR valódi motorral, azonos 1800 mintán (`gray_norm`). Tesseract CER 0,40% / ékezet 6015/6030 / 206 ms / 45 MiB; PaddleOCR CER 1,90% / ékezet 5464/6030 / 989 ms / 551 MiB, de a számokban jobb (0% vs 0,72%). Alapértelmezés: Tesseract; a PaddleOCR választható. A Windows OCR kizárva (nincs magyar nyelv). |

### Fejlesztés közben talált és javított hibák

1. **TSV-kimenet:** a Tesseract a `tsv` konfigurációs nevet egyedi nyelvi adatmappával nem találja, és **csendben** sima szöveget ad. Javítás: `-c tessedit_create_tsv=1`.
2. **Kitalált szöveg üres buborékra:** az előfeldolgozás 255-ös fehér kerete mesterséges élt hozott létre, amelyből a motor szöveget „olvasott” (6/6). Javítás: kontrasztnyújtás és háttérszínű keret.
3. **Emoji:** csak-emoji buborékra kitalált szöveg. Javítás: piktogram-maszkolás méret- és sűrűségszűrővel, a mérethez arányos takarással.
4. **Túl érzékeny maszkolás:** a színaltömörítés okozta színes betűszegélyt (8–15 px) emojinak vette, és betűket takart le. Javítás: méret- és sűrűségküszöb.
5. **A feladónév színes betűit letakarta.** Javítás: a feladócímke-régióban nincs maszkolás.
6. **Csendes nyelvkiesés:** sérült magyar modellnél a Tesseract angollal fut tovább, 0-s kóddal. Javítás: a hibakimenet figyelése, strukturált hiba.
7. **Tesztgenerátor:** a hosszú magyar sorok kilógtak a buborékból (nem tördelt). Javítás: tördelés; ez nem a felismerő hibája volt.
8. **Alapértelmezett változat:** a benchmark szerint a 2× nagyítás ront, és csak-emojira szöveget talál ki. A bizonyosság-alapú választás ilyenkor a kitalált szöveget preferálná. Döntés: egyetlen `gray_norm` változat.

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

## Tesztek (2026-11-29, `scripts	est.ps1` → 0)

| Ellenőrzés | Eredmény |
| --- | --- |
| pytest | **226 sikeres, 1 kihagyva** (227 teszt), 15 subteszt – FFmpeg-gel és PaddleOCR-ral együtt futtatva (2026-11-30) |
| ↳ kihagyva | `test_symlink_rejected` (fejlesztői mód nélkül nem hozható létre link; a junctiont a `test_junction_parent_rejected` lefedi) |
| ↳ M4 egységtesztek | `test_ocr_units.py`, `test_paddle_units.py`: CER/WER, NFC, kategóriák, előfeldolgozás, profil-pin, Paddle modellfájl-hash és hibás/hiányzó fájl |
| ↳ M4 integráció | Tesseract valódi motoros tesztek; `test_m4_paddle.py` valódi PaddleOCR 3.7.0 / PaddlePaddle 3.3.1 környezetben, helyi modellekkel |
| ruff (D, S, BLE) | hibátlan (src, tests, benchmark) |
| mypy (strict) | hibátlan, 50 forrásfájl |
| dotnet | kihagyva (nincs `FCT.sln` – M7) |
| OCR-benchmark | Tesseract: 1800 × 5 változat; PaddleOCR: 1800 × `gray_norm` (1793 s); 120 mintás közvetlen részhalmaz is. |

Dokumentáltság: minden új modul magyar fejléccel, minden függvény/osztály/teszt magyar docstringgel; az SQL migráció kommentezve; a profilok `ocr` szakasza leírva (`profiles/*/README.md`); `docs/OCR.md`.

## Ismert korlátok és kockázatok

- **Valódi felvételen nem validált** sem a layout, sem az OCR (2026-11-29: nincs felhasználható valódi Signal-minta). Az OCR-mérés Windows-betűkkel készült; az Android Roboto betűje nem volt mérhető.
- **PaddleOCR-összevetés hiányzik** (jóváhagyásra vár); a Windows OCR kizárva (nincs magyar nyelv).
- Több előfeldolgozási változatnál a bizonyosság-alapú választás üres régiónál a kitalált szöveget részesítheti előnyben – ezért alapértelmezés az egyetlen `gray_norm`.
- Emojit tartalmazó feladónévnél az emoji nem jelölt; generikus profilban nincs OCR-régió.
- Layout (M3): tapéta, színátmenetes buborék, fekvő tájolás, kijelzőfotó nem támogatott; 10 dp alatti szelet, 18 dp alatti csatolmány-csík, levágott avatar nem jelölt; automatikus profilfelismerés nincs.
- Korábbi mérföldkövekből: ACL, audit lánc vége, dekódolási limitek, licencek (FFmpeg GPL build, PyAV beépített FFmpeg) – nyitott, dokumentált.

## Következő lépés

M5 (Rekonstrukció) – jóváhagyva 2026-11-29-én, folyamatban. Megjegyzés: a PaddleOCR-integrációt és a 120 mintás összevetést egy másik munkamenet készítette (2026-11-29 23:02–23:42); a teljes 1800 mintás futás is lefutott, az eredményt a jelen munkamenet ellenőrizte és dokumentálta, a teljes tesztkaput FFmpeg-gel és PaddleOCR-ral újrafuttatta.
