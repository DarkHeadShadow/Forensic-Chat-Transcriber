# FCT 0.1.0-alpha.1 – kiadási leírás

**Státusz: alpha.** A csomag helyben készül (`scripts/build_alpha.py`), a kiadott alpha binárisok a GitHub Release oldalon vannak; PyAV-val épültek, ezért a csomag egésze GPL-3.0 szerint terjeszthető (licenses/). Éles ügyadat feldolgozására nem validált.

## 1. Mit tartalmaz

- **Windows grafikus felület (`FCT.exe`) és CLI:**
  - ügy, bizonyíték, feldolgozás (Signal Android, álló, HU/EN);
  - kézi javítás, keresés;
  - export (HTML/JSON/CSV/TXT) SHA-256 manifesttel;
  - önellenőrzés.
- **Offline működés.** Futásidőben nincs hálózati forgalom, telemetria, felhős OCR vagy modellletöltés. Teszt bizonyítja: a teljes lánc lefut letiltott hálózattal (`tests/integration/test_m8_offline.py`), és a motorban nincs hálózati modul.
- **AI csak opcionálisan.** A program AI nélkül teljes funkcionalitású. Az M10 AI-javaslat alapból kikapcsolt; helyi futtatót (Ollama) és modellt igényel, ezeket a csomag nem tartalmazza (docs/AI.md).

## 2. A csomag felépítése (`dist/FCT-0.1.0a1/`)

| Mappa / fájl | Tartalom |
| --- | --- |
| `FCT.cmd` | indító (a csomag saját Pythonját, motorját, profiljait és nyelvi adatait állítja be) |
| `FCT-check.cmd` | önellenőrzés: lenyomatok, környezet, teljes CLI-folyamat a mintán, hálózat nélkül |
| `app/` | FCT.exe (Release, keretrendszer-függő .NET 10) |
| `python/`, `site/`, `engine/` | Python 3.13; futásidejű csomagok (a RECORD szerinti hash-sel ellenőrizve); fct_engine |
| `profiles/`, `assets/`, `models/tessdata/` | profilok; változatlan arculat; hun/eng/osd nyelvi adatok (profil-lenyomattal ellenőrizve) |
| `docs/`, `samples/` | leírások, licencek, SBOM; szintetikus bemutató videó |
| `SHA256SUMS` | a csomag minden fájljának lenyomata |

## 3. Előfeltételek a célgépen

| Komponens | Megjegyzés |
| --- | --- |
| Windows 10/11 x64 | |
| .NET 10 Desktop Runtime | az FCT.exe keretrendszer-függő |
| ffprobe (FFmpeg) | `PATH`-on vagy `FCT_FFPROBE`. **Licenc:** a fejlesztői gyan.dev build GPL-3.0, ezért nincs a csomagban. |
| Tesseract 5.5 | alapértelmezett helyén vagy `FCT_TESSERACT`; a nyelvi adatok a csomagban vannak |

## 4. Telepítés és offline telepítési teszt (VM)

1. Másolja a `FCT-0.1.0a1.zip` fájlt a célgépre, és ellenőrizze a ZIP SHA-256 lenyomatát (a build kiírja).
2. Csomagolja ki egy írható mappába.
3. Futtassa: `FCT-check.cmd`. Minden sor `[OK]` kell legyen.
4. Indítsa: `FCT.cmd`.

**Offline telepítési teszt (plan.md M8) – RÉSZBEN KÉSZ.** Windows Sandboxban (tiszta Windows 11) hálózat nélkül és hálózattal lefutott; lásd docs/COMPONENTS.md. Nyitott: a Tesseract és a .NET Desktop Runtime valódi telepítése a tiszta gépen, és a próba teljesen új VM-ben.
- Hálózat nélküli Windows VM-ben (hálózati adapter letiltva) végzendő el a fenti 1–4. lépés, és a 6. pont ellenőrzőlistája.
- A VM létrehozásához rendszergazdai jog és felhasználói döntés kell, ezért a fejlesztési munkamenetben nem készült el.
- Helyben, tiszta környezetben az önellenőrzés minden ponton `[OK]` (2026-11-30): a `.venv` és a repository nélkül, ékezetes telepítési útvonalon, a futás közbeni hálózati hozzáférés a Python folyamaton belül tiltva. A csomagolt FCT.exe betölti az ügyet. A teszt közben javítva: az ékezetes útvonal a Tesseractnál (STATUS.md).

## 5. Release gate

A gate szkript: `scripts/release_gate.py`; a jelentés: `docs/release/alpha-gate-<dátum>.md`.

| Rész | Tartalom | Következmény |
| --- | --- | --- |
| Kritikus kapu (kötelező) | integritás, provenance, offline, XSS/CSV, ismétlődő üzenet, kézi javítás és a GUI smoke teszt (forrásra ugrás, javítás, export, újranyitás) | mind sikeres, kihagyás nélkül |
| Célértékek (plan.md 10.) | a teljes e2e benchmark ([docs/BENCHMARK.md](BENCHMARK.md)) | az elmaradt célok alpha korlátozásként jelölve |

**Eredmény (2026-11-30):**
- **Kritikus kapu: TELJESÜL.** Egyetlen engedélyezett, indokolt kihagyás van: a symlink teszt, mert jogosultság nélkül nem hozható létre symlink; ugyanezt a junction-teszt lefedi.
- **Célértékek:** mind teljesülnek, a szintetikus készleten:
  - recall és precision 100% (414/414);
  - téves összevonás 0/414;
  - CER 0,13%;
  - forráslefedettség 100%.
- **Fenntartás:** a téves összevonás <0,1%-os célja ekkora mintán statisztikailag nem igazolható (95% CI felső határa 0,9%).

## 6. Kézi ellenőrzőlista (VM-ben és valódi kijelzőn)

- [ ] `FCT-check.cmd`: minden `[OK]`.
- [ ] FCT.exe indul, az indítókép és a fejléc logója látható; a Névjegy ablakban a logó arányos.
- [ ] Windows méretezés 100%, 125%, 150%, 200%; monitorváltás két eltérő DPI-jű monitor közt. A szöveg és a logó éles, nem vágott. (Arculati B6, kézi rész.)
- [ ] Sötét és világos témában minden szöveg olvasható, a legördülő listákban is.
- [ ] Ügy létrehozása, a minta felvétele, feldolgozás, megszakítás és folytatás.
- [ ] Üzenet kiválasztása, forrásra ugrás, előző/következő képkocka, videó pozicionálása.
- [ ] Javítás, mentés, jóváhagyás; kilépés mentetlen módosítással (figyelmeztetés); újranyitás.
- [ ] Export (HTML) megnyitása böngészőben: státuszok, figyelmeztetés, logó; `verify-export` → ép.

## 7. Ismert korlátok (alpha)

- **Valódi felvétel:** a pontosság csak szintetikus Signal-szerű felületen mért. Egy valódi Signal-felvétel 90 másodperces részletén hibakeresés és javítás történt (CHANGELOG), referencia-átirat nélkül; valódi felvételen mért pontosság ezért nem állítható.
- **Támogatott profil:** Signal Android, álló, világos/sötét téma, HU/EN. Nem támogatott: tapéta, kijelzőfotó, fekvő tájolás, iOS, más messengerek (M9).
- **Mérés:** a benchmark elmaradt céljai a gate-jelentésben szerepelnek. A szegmensek összekapcsolása kézi döntés; a valódi DPI-ellenőrzés és a VM-teszt kézi lépés.
- **Licenc:** a forráskód Apache-2.0 (LICENSE, NOTICE); az arculatra a licenc nem terjed ki. A kiadott csomag tartalmazza a PyAV-ot, ezért egésze GPL-3.0 szerint terjeszthető, a források mellékelésével (ADR 0005 módosítása). Az ffmpeg/ffprobe program nem része; a telepítő kérésre, ellenőrzött forrásból tölti le (docs/COMPONENTS.md).
- **Bináris kiadás előtt nyitott:** a csomag újraépítése a jelenlegi kóddal; a release gate újrafuttatása (utoljára M8-ban futott); a docs/THIRD_PARTY.md kiegészítése a csomagolt Pythonnal és az OpenCV FFmpeg-könyvtárával.
- **Név:** az „FCT – Forensic Chat Transcriber” név ideiglenes, védjegy szempontjából nem tisztázott (docs/NAMING.md).
- **Csomagolás:** kicsomagolható mappa és Inno Setup telepítő (`installer/FCT.iss`); a telepítő a fejlesztői gépen és Windows Sandboxban kipróbálva.
