# FCT – felhasználói útmutató (alpha)

Ez az útmutató a vizsgálóknak szól. Leírja, hogyan dolgozható fel egy chatet tartalmazó képernyőfelvétel, hogyan javíthatók kézzel a felismerési hibák, és hogyan exportálható az eredmény.

> **Fontos.**
> - Az FCT a felvételen **látható** üzeneteket rekonstruálja. Nem állít vissza eredeti messenger-adatbázist, és nem pótol hiányzó tartalmat.
> - Az export **nem automatikusan hiteles jegyzőkönyv**. A nem ellenőrzött üzenetek nem tekinthetők hitelesítettnek.
> - Az alpha változat szintetikus mintán validált (docs/RELEASE.md).

## 1. Indítás

| Telepítés | Indítás |
| --- | --- |
| Alpha csomag | `FCT.cmd` a csomag gyökeréből |
| Fejlesztői elrendezés | `FCT.exe` (lásd README) |

A program induláskor az utoljára megnyitott ügyet nyitja meg újra. A nyelv (magyar / angol) és a téma (sötét / világos) a menüből váltható, és a beállítás megmarad.

## 2. Ügy és bizonyíték

1. **Ügy → Új ügy…**: válasszon egy üres mappát. Az ügy minden adata ebbe kerül: bizonyíték-munkapéldány, képkockák, kivágások, adatbázis, napló, exportok.
2. **Ügy → Bizonyíték felvétele…**: válassza ki a felvételt (MP4, MOV, MKV, PNG, JPG).
   - Az eredeti fájl csak olvasásra nyílik meg.
   - A program SHA-256 lenyomatot számol, és a munkapéldányon dolgozik.
3. Válassza ki a bizonyítékot és a **profilt** a felvétel alkalmazása szerint: `signal-android`, `whatsapp-android` vagy `viber-android` (az utóbbi kettő M9, szintetikus felületen kalibrálva). A profilt nem ismeri fel a program automatikusan. Az OCR-nyelvek alapértelmezése `hun,eng`. Indítsa a **Feldolgozás** gombbal.
   - A haladás az állapotsorban látszik.
   - A feladat a **Megszakítás** gombbal leállítható. A megszakított feldolgozás folytatható: újraindításkor a kész lépéseket újrahasznosítja.

## 3. Ellenőrzés és javítás

A jobb oldalon az üzenetek buborékként jelennek meg. Minden üzenet mellett szövegesen és ikonnal is látszik a státusza:

| Ikon és státusz | Jelentés |
| --- | --- |
| ? nem ellenőrzött | a rekonstrukció nem jelzett bizonytalanságot, de senki nem ellenőrizte |
| ! ellenőrizendő | bizonytalanság (pl. csak részben látszott, alacsony OCR-bizonyosság), vagy mentett, de még nem jóváhagyott javítás |
| ✔ ellenőrzött / ellenőrzött, javított | jóváhagyva (változtatás nélkül / javítással) |
| ✖ olvashatatlan · ⊘ kizárt | vizsgálói döntés |

**Szűrés:** státusz, irány, szöveg (ékezet nélkül is) és dátum szerint. A számlálók státuszonként mutatják az üzenetek számát.

**Navigáció:**

| Billentyű | Művelet |
| --- | --- |
| Alt+↓ / Alt+↑ | következő / előző ellenőrizendő üzenet |
| Alt+→ / Alt+← | következő / előző képkocka |
| Ctrl+S | mentés |

### A forrás ellenőrzése

Üzenet kiválasztásakor középen a **pontos képkocka** jelenik meg, a forrásbuborék kiemelve; a nézet odagörget.
- A források listájából másik forrás választható, majd **Ugrás a forrásra**.
- A **Videó** fülön a lejátszó a forrás idejére ugrik. Ez a pozicionálás közelítő; a bizonyíték mindig a pontos képkocka.

### Javítás

1. A **Nyers OCR** mező a felismert szöveget mutatja; ez nem szerkeszthető, és megmarad.
2. A **Munkaváltozat** mezőben javítsa a szöveget (ékezetek, sortörések).
   - A feladó, a látható idő és az irány is javítható.
   - A nem igazolható adat „ismeretlen”-nek jelölhető.
3. Írjon **indoklást**, majd **Mentés**. A mentett javítás „ellenőrizendő” marad.
4. Ellenőrzés után **Jóváhagyás**. A mentés és a jóváhagyás szándékosan két lépés.

**Egyéb műveletek:**

| Művelet | Használat |
| --- | --- |
| Kizárás | Téves felismerés (nem chatüzenet). Nem törlés: visszavonható. |
| Eredeti visszaállítása | A rekonstrukció eredményére állítja vissza; új eseményként naplózódik. |
| Összevonás | Két kijelölt, szomszédos üzenet (Ctrl+kattintás). Például ha egy üzenet tévesen két részre esett, vagy ugyanaz kétszer szerepel. |
| Szétválasztás | A munkaváltozat szövegében egy csak `---` tartalmú sor jelöli a határt. |
| ▲ Fel / ▼ Le | Sorrend javítása. |
| Hiányzó üzenet felvétele | Húzzon téglalapot a buborékra a képkockán, írja be a szövegét és irányát, majd **Felvétel a kijelölt után**. Az új üzenet forrása a kijelölt terület. |
| Kijelöltek jóváhagyása… | Csak előnézet után fut; minden üzenet külön naplózódik. |

**Védelem:**
- Mentetlen módosításnál a program üzenetváltáskor és kilépéskor rákérdez.
- Ha az üzenetet közben más is módosította, a program betölti a friss állapotot, de az Ön szerkesztését megtartja; ellenőrizze, majd mentse újra.

Minden módosítás előzménye a **Előzmény** részben látható: ki, mikor, mit és miért változtatott.

## 3a. AI-javaslatok (opcionális, M10)

Az **AI** menüben bekapcsolható. Alapból kikapcsolt; kikapcsolva a program semmilyen AI-kérést nem küld.

Feltétel: a gépen fut az Ollama a MiniCPM-OCR modellel (`127.0.0.1:11434`). Az FCT modellt nem tölt le, és csak a helyi gépre csatlakozik.

- **Javaslat kérése:** a kijelölt üzenet forráskivágását a modell felolvassa. A javaslat külön listában jelenik meg; a nyers OCR és a munkaváltozat nem változik.
- **Gyanújelzések** (pirossal):
  - `repetition`: ismétlődő szöveg;
  - `prompt_echo`: a kérés szövegét írta vissza;
  - `text_where_ocr_empty`: az OCR üres, a modell mégis írt valamit;
  - `much_longer_than_ocr`: jóval hosszabb, mint az OCR-szöveg;
  - `truncated`: a kimenet a korlátnál megszakadt.

  A jelzés nélküli javaslat is lehet hibás.
- **Átvétel:** csak a kivágással összevetve, indoklással. Az átvétel **mentés, nem jóváhagyás** (az üzenet „ellenőrizendő” lesz); az előzményben az AI-eredet és a modell látszik.
- **Elutasítás:** indoklással; az üzenet nem változik.

**Figyelem:** a mérés szerint a modell a magyar ő/ű betűt gyakran ó/ö, ü betűre cseréli, és üres kivágásra szöveget talál ki (docs/AI.md). Ékezetes szövegnél a hagyományos OCR a megbízhatóbb.

CLI: `python -m fct_engine ai status|suggest|list|accept|reject` (lásd `--help`).

## 4. Export

1. Válassza ki a formátumot (HTML, JSON, CSV, TXT) és a változatot:

   | Változat | Tartalom |
   | --- | --- |
   | munkaváltozat | minden üzenet a státuszával |
   | csak jóváhagyott | csak a jóváhagyott üzenetek; a program részlegesként jelöli |
   | nyers OCR | a review előtti állapot |
   | összehasonlító | a munkaváltozat a nyers értékkel együtt |

2. **Export** – adja meg a fájlnevet. Létező fájlt a program nem ír felül.
3. A fájl mellé `.manifest.json` kerül, a fájlok SHA-256 lenyomatával, és mellé a review-előzmény is.

**Ellenőrzés a címzettnél:**

```powershell
FCT-check.cmd                     # a csomag önellenőrzése
python -m fct_engine verify-export --manifest <export>.manifest.json
```

## 5. Hibaelhárítás

| Jelenség | Teendő |
| --- | --- |
| Piros sáv: „A feldolgozómotor leállt” | **Motor újraindítása**. Ha ismétlődik, futtassa: `FCT-check.cmd`. |
| A feldolgozás „részleges” | A felvételben lefedetlen szakasz van (pl. túl gyors görgetés). Ellenőrizze a hiányokat, vagy készítsen lassabb felvételt. |
| Sok „ellenőrizendő” üzenet | Rossz képminőség vagy nem támogatott felület. Támogatott: a Signal, a WhatsApp és a Viber Android álló felülete (a választott profilnak egyeznie kell a felvétellel). |
| Az ffprobe vagy a Tesseract nem található | Lásd docs/RELEASE.md, előfeltételek. |
