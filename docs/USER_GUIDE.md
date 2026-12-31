# FCT – használati útmutató (alpha)

[English version](USER_GUIDE.en.md)

Az FCT (Forensic Chat Transcriber) egy chatet mutató képernyőfelvételből visszaállítja az olvasható üzeneteket. Minden üzenetnél megmutatja, a felvétel melyik képkockáján látható. A program a saját gépén dolgozik, a felvételt nem küldi el sehova.

> **Fontos.**
> - **Alpha változat, kipróbálásra. Éles ügyadat feldolgozására nem alkalmas:** a pontosságát csak szintetikus (mesterségesen készített) mintán mérték.
> - Az FCT a felvételen **látható** üzeneteket rekonstruálja. Nem állít vissza messenger-adatbázist, és nem pótol hiányzó tartalmat.
> - Az export **nem automatikusan hiteles jegyzőkönyv**. A felismerés hibázhat, ezért minden fontos üzenetet vessen össze a forrásképpel.

## Tartalom

1. [Telepítés](#1-telepítés)
2. [A felvétel elkészítése](#2-a-felvétel-elkészítése)
3. [Gyors kezdés](#3-gyors-kezdés)
4. [Ügy, bizonyíték, feldolgozás](#4-ügy-bizonyíték-feldolgozás)
5. [Ellenőrzés és javítás](#5-ellenőrzés-és-javítás)
6. [Export és annak ellenőrzése](#6-export-és-annak-ellenőrzése)
7. [AI-javaslatok (nem kötelező)](#7-ai-javaslatok-nem-kötelező)
8. [Hibaelhárítás](#8-hibaelhárítás)
9. [Adatvédelem és eltávolítás](#9-adatvédelem-és-eltávolítás)

## 1. Telepítés

### Előfeltételek

| Mire van szükség | Megjegyzés |
| --- | --- |
| Windows 10 vagy 11, 64 bites | |
| [.NET 10 Desktop Runtime](https://dotnet.microsoft.com/download/dotnet/10.0) | a grafikus felülethez |
| [Tesseract OCR 5.5](https://github.com/UB-Mannheim/tesseract/wiki) | a szövegfelismeréshez; az alapértelmezett helyre telepítse |
| ffmpeg és ffprobe | új videó feldolgozásához; a telepítő kérésre letölti |

### Letöltés

A [Releases oldalról](https://github.com/DarkHeadShadow/Forensic-Chat-Transcriber/releases) a legfrissebb kiadást töltse le. Két lehetőség közül választhat:

- `FCT-…-setup.exe` – telepítő (ajánlott);
- `FCT-….zip` – telepítés nélkül, kicsomagolva futtatható.

A letöltött fájl épségét a `SHA256SUMS.txt` alapján ellenőrizheti (PowerShell):

```powershell
Get-FileHash .\FCT-<verzió>-setup.exe -Algorithm SHA256
```

A kapott értéknek egyeznie kell a `SHA256SUMS.txt` megfelelő sorával.

### Telepítővel

1. Indítsa el a `setup.exe` fájlt. Rendszergazdai jog nem kell.
2. A telepítő nincs digitálisan aláírva, ezért a Windows figyelmeztethet. Ha a lenyomat egyezik: **További információ → Futtatás mindenképpen**.
3. A telepítő ablakai angol nyelvűek. Fogadja el a licencet, majd jelölje be az **ffmpeg és ffprobe letöltése** lehetőséget (kb. 115 MB, internetkapcsolat kell). Alapból nincs bejelölve.
4. Ha valamelyik előfeltétel hiányzik, a telepítő megnevezi.
5. Indítás: **Start menü → FCT**.

### ZIP-ből

1. Csomagolja ki a ZIP-et egy írható mappába.
2. Az ffmpeg.exe és az ffprobe.exe fájlt tegye a `tools\ffmpeg` mappába a kicsomagolt mappán belül (vagy legyenek a PATH-on).
3. Futtassa a `FCT-check.cmd` fájlt. Minden sornak `[OK]`-t kell mutatnia.
4. Indítás: `FCT.cmd`.

Az önellenőrzés (`FCT-check.cmd`) a telepített változatban is ott van a program mappájában.

## 2. A felvétel elkészítése

A végeredmény minősége leginkább a felvételen múlik.

**Támogatott:** a Signal, a WhatsApp és a Viber Android-os, **álló** nézete. A Signalnál a világos és a sötét téma, magyar és angol felülettel. A WhatsApp- és a Viber-profil csak szintetikus felületen van beállítva, ezért ezeknél még alaposabban ellenőrizzen.

**Nem támogatott:** fekvő tájolás, egyedi háttérkép (tapéta), a kijelző lefényképezése vagy külső kamerás felvétele, iOS, más alkalmazások.

**Tanácsok:**
- Használja a telefon beépített képernyőfelvevőjét.
- Lassan, egyenletesen görgessen, egy irányban. A túl gyors görgetés hiányt okozhat.
- Egy felvételben egy beszélgetést rögzítsen.
- Ne vágja, ne méretezze át, és ne küldje át olyan alkalmazáson, amely újratömöríti a videót.
- Tartsa meg az eredeti fájlt változatlanul.
- Ha a felvétel fekete lesz, a chatalkalmazás képernyővédelmi beállítása tilthatja a rögzítést.

Elfogadott fájlok: MP4, MOV, MKV, PNG, JPG.

## 3. Gyors kezdés

A program mappájában a `samples` alatt van egy szintetikus bemutató videó, ezzel kockázat nélkül kipróbálhatja a teljes folyamatot.

1. **Ügy → Új ügy…** – válasszon egy üres mappát.
2. **Bizonyíték felvétele…** – válassza ki a videót.
3. Jelölje ki a bizonyítékot, válassza a **signal-android** profilt, majd **Feldolgozás**.
4. Lépjen végig az ellenőrizendő üzeneteken (**Alt+↓**), javítson, majd **Jóváhagyás**.
5. A bal alsó **Export** dobozban válasszon formátumot, majd **Export**.

A nyelvet a **Nyelv**, a sötét vagy világos megjelenést a **Téma** menüben válthatja; a beállítás megmarad.

### A főablak

| Rész | Tartalom |
| --- | --- |
| bal oldal | bizonyítékok, feldolgozás, export |
| közép | **Pontos képkocka** és **Videó** fül |
| jobb oldal | szűrők, üzenetlista, szerkesztő, források, előzmény |

## 4. Ügy, bizonyíték, feldolgozás

1. Az **ügy** egy mappa. Minden ide kerül: a bizonyíték munkapéldánya, a képkockák, a kivágások, az adatbázis, a napló és az exportok. Meglévő ügyet az **Ügy → Ügy megnyitása…** nyit meg; induláskor a program az utoljára használtat tölti be.
2. **Bizonyíték felvételekor** az eredeti fájl csak olvasásra nyílik meg. A program SHA-256 lenyomatot számol, és a munkapéldányon dolgozik.
3. **Feldolgozás előtt** állítsa be:
   - **Profil:** a felvételen látható alkalmazás (`signal-android`, `whatsapp-android`, `viber-android`). A program ezt nem ismeri fel magától. A `generic` profil nem keres üzenetbuborékokat, ezért átirat készítésére nem alkalmas.
   - **OCR-nyelvek:** alapértelmezés `hun,eng`.
4. A haladás az alsó állapotsorban látszik. A **Megszakítás** leállítja a feladatot; újraindításkor a kész lépéseket nem végzi el újra.

## 5. Ellenőrzés és javítás

Az üzenetek buborékként jelennek meg, mindegyiken látszik a státusza:

| Státusz | Jelentés |
| --- | --- |
| ? nem ellenőrzött | a program nem jelzett bizonytalanságot, de még senki nem nézte meg |
| ! ellenőrizendő | bizonytalan (pl. csak részben látszott, alacsony felismerési bizonyosság), vagy mentett, de még nem jóváhagyott javítás |
| ✔ ellenőrzött / ellenőrzött, javított | jóváhagyva, változtatás nélkül vagy javítással |
| ✖ olvashatatlan · ⊘ kizárt | vizsgálói döntés |

A „nem ellenőrzött” nem jelent hibátlant.

**Szűrés:** státusz, irány, szöveg (ékezet nélkül is) és dátum (ÉÉÉÉ-HH-NN) szerint.

**Billentyűk:**

| Billentyű | Művelet |
| --- | --- |
| Alt+↓ / Alt+↑ | következő / előző ellenőrizendő üzenet |
| Alt+→ / Alt+← | következő / előző képkocka |
| Ctrl+S | mentés |

### A forrás megtekintése

Ha kiválaszt egy üzenetet, középen megjelenik a **pontos képkocka**, rajta kiemelve a forrásbuborék.

- Ha több forrás van, a **Források** listából választhat, majd **Ugrás a forrásra**.
- A **Videó** fülön a lejátszó a forrás idejére ugrik. Ez csak közelítő; a bizonyíték mindig a pontos képkocka.

### Javítás lépései

1. A **Nyers OCR** mező a felismert szöveg. Nem szerkeszthető, és megmarad.
2. A **Munkaváltozat** mezőben javítsa a szöveget. A **Feladó**, az **Irány** és a **Látható idő** is javítható; ami nem állapítható meg, az „ismeretlen”.
3. Írjon **indoklást** (kötelező), majd **Mentés**.
4. Ellenőrzés után **Jóváhagyás**. A mentés és a jóváhagyás szándékosan két külön lépés.

### További műveletek

| Művelet | Mire való |
| --- | --- |
| Kizárás | téves felismerés (nem chatüzenet); nem törlés, visszavonható |
| Eredeti visszaállítása | vissza a program eredeti eredményére |
| Összevonás | két szomszédos üzenet (Ctrl+kattintás), ha egy üzenet két részre esett vagy kétszer szerepel |
| Szétválasztás | ha két üzenet egybeolvadt: a munkaváltozatban egy csak `---` tartalmú sorral jelölje a határt |
| ▲ Fel / ▼ Le | sorrend javítása |
| Hiányzó üzenet felvétele | húzzon téglalapot a buborékra a képkockán, írja be a szöveget és az irányt, majd **Felvétel a kijelölt után** |
| Kijelöltek jóváhagyása… | előnézet után hagyja jóvá a kijelölteket |

Minden módosítás látszik az **Előzmény** részben: ki, mikor, mit és miért változtatott. Mentetlen módosításnál a program rákérdez, mielőtt elvetné.

## 6. Export és annak ellenőrzése

1. Válasszon **formátumot** (HTML, JSON, CSV, TXT) és **változatot**:

   | Változat | Tartalom |
   | --- | --- |
   | munkaváltozat | minden üzenet a státuszával |
   | csak jóváhagyott | csak a jóváhagyott üzenetek; a program részlegesnek jelöli |
   | nyers OCR | az ellenőrzés előtti állapot |
   | összehasonlító | a munkaváltozat a nyers értékkel együtt |

2. Nyomja meg az **Export** gombot, és adja meg a fájlnevet. Meglévő fájlt a program nem ír felül. Az elkészült fájl útvonala az állapotsorban jelenik meg.
3. A fájl mellé `.manifest.json` kerül a lenyomatokkal, valamint a módosítások előzménye.

A **RÉSZLEGES export** jelzés azt jelenti, hogy nem minden tartalom van benne (például a felvételen lefedetlen szakasz van, vagy csak a jóváhagyottakat exportálta).

A HTML export a forrásképekre hivatkozik, nem tartalmazza őket. Ha a képek is kellenek a címzettnek, az ügymappa szerkezetét is át kell adni.

**Az export épségének ellenőrzése** (PowerShell, a program mappájából; a telepített változat alapértelmezett helye `%LOCALAPPDATA%\Programs\FCT`):

```powershell
$env:PYTHONPATH = "$PWD\engine;$PWD\site"
.\python\python.exe -m fct_engine verify-export --manifest "D:\ugy\exports\export.html.manifest.json"
```

## 7. AI-javaslatok (nem kötelező)

Alapból kikapcsolt, az **AI** menüben kapcsolható be. A program AI nélkül is teljes értékű.

Feltétele, hogy a gépen fusson az Ollama a MiniCPM-OCR modellel (`127.0.0.1:11434`). Az FCT modellt nem tölt le, és csak a helyi géphez csatlakozik.

- **Javaslat kérése:** a modell felolvassa a kijelölt üzenet képkivágását. A nyers OCR és a munkaváltozat nem változik.
- **Átvétel:** csak a kivágással összevetve, indoklással. Ez mentés, nem jóváhagyás.
- **Elutasítás:** indoklással.

**Figyelem:** a modell tévedhet, és szöveget is kitalálhat. A magyar ő/ű betűt gyakran elrontja. A pirossal jelölt gyanújelzéseket vegye komolyan, de a jelzés nélküli javaslat is lehet hibás. Részletek: `AI.md`.

## 8. Hibaelhárítás

| Jelenség | Teendő |
| --- | --- |
| A program nem indul, .NET-et kér | telepítse a .NET 10 **Desktop** Runtime-ot |
| Az ffprobe nem található | futtassa újra a telepítőt a letöltés bejelölésével, vagy másolja az ffmpeg.exe és ffprobe.exe fájlt a `tools\ffmpeg` mappába |
| A Tesseract nem található | telepítse az alapértelmezett helyre |
| Piros sáv: „A feldolgozómotor leállt” | **Motor újraindítása**; ha ismétlődik, futtassa a `FCT-check.cmd` fájlt |
| A feldolgozás „részleges” | a felvételben lefedetlen szakasz van (pl. túl gyors görgetés); ellenőrizze, vagy készítsen lassabb felvételt |
| Sok az „ellenőrizendő” üzenet | gyenge képminőség, rossz profil vagy nem támogatott felület |
| Hiányzik vagy kétszer szerepel egy üzenet | vesse össze a képkockákkal; **Hiányzó üzenet felvétele** vagy **Összevonás** |

Hibát a [GitHub Issues](https://github.com/DarkHeadShadow/Forensic-Chat-Transcriber/issues) oldalon jelezhet. **Ne csatoljon valódi beszélgetést, képernyőképet vagy ügymappát:** az oldal nyilvános.

## 9. Adatvédelem és eltávolítás

- A program nem küld adatot a hálózatra. A telepítő csak akkor tölt le, ha ezt bejelöli.
- Az **ügymappa** a teljes felvételt és az üzeneteket tartalmazza, titkosítás nélkül. Kezelje úgy, mint magát a bizonyítékot.
- A beállítások (utolsó ügy, nyelv, téma) helye: `%APPDATA%\FCT`.
- Eltávolítás: **Windows Gépház → Alkalmazások**. Az ügymappák megmaradnak; ha nincs rájuk szükség, külön törölje őket.

## Licenc

A kiadott csomag egésze GPL-3.0 szerint terjeszthető; az FCT saját forráskódja Apache-2.0. Részletek a program mappájában: `LICENSE-PACKAGE.txt`.
