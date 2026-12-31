# Külön telepítendő komponensek (PyAV, FFmpeg)

> A 0.1.0-alpha.1 kiadott csomag a PyAV-ot **tartalmazza** (GPL-3.0, lásd `licenses/`); ennek telepítője csak az ffmpeg-et és ffprobe-ot tölti le. Az alábbi, PyAV-ra vonatkozó leírás a PyAV nélkül épített csomagra érvényes.

Az FCT csomag szándékosan **nem tartalmaz GPL-es kódot**, ezért az FCT saját licence az Apache-2.0 lehet (ADR 0005).

| Komponens | Mire kell | Licenc | Hol van |
| --- | --- | --- | --- |
| PyAV (`av`) | videódekódolás (a feldolgozáshoz) | BSD-3; a kerékcsomag FFmpeg-könyvtárai LGPL, és GPL-es x264/x265 részeket is tartalmaznak | `site/` mappa, külön telepítve |
| `ffmpeg` / `ffprobe` | médiametaadat (ffprobe), tesztek | LGPL vagy GPL (a build szerint) | `FCT_FFMPEG` / `FCT_FFPROBE` változó, PATH vagy ismert hely |

**Nélkülük** a program indul, és a review, keresés, export és ellenőrzés működik már feldolgozott ügyeken; új videó feldolgozása `pyav_missing` hibát ad.

## Telepítés

1. **Telepítő által (opcionális, a felhasználó kifejezett kérésére).** A telepítő megmutatja, mit tölt le, honnan, melyik verziót és milyen licenccel, és csak jóváhagyás után tölti le. A fájlokat a rögzített SHA-256 lenyomat szerint ellenőrzi; eltérésnél nem telepít. A forrásokat és a lenyomatokat a [components.json](../components.json) rögzíti.
2. **Kézzel / offline.** A felhasználó a komponenst maga szerzi be (pl. saját FFmpeg-build), és megadja az útvonalat. Air-gapped gépen ez az egyetlen út.

## Állapot

- A `components.json` lenyomatai rögzítve vannak (2026-12-01): a PyAV-é a PyPI metaadatából, az ffmpeg-é a build gazdájának `.sha256` fájljából. A binárisokat nem töltöttük le. A lenyomat és a fájl azonos forrásból jön: az átviteli sérülést és a cserét észleli, a forrás kompromittálását nem. Kiadás előtt érdemes független úton is ellenőrizni.
- A telepítő forgatókönyve elkészült: [installer/FCT.iss](../installer/FCT.iss). **Lefordítva** és a fejlesztői gépen kipróbálva (Inno Setup 6, 2026-12-01): `dist/FCT-0.1.0a1-setup.exe`.

Próbatelepítés (rendszergazdai jog nélkül, ideiglenes mappába, szűkített PATH-szal):
- **Komponensek nélkül:** települ; az önellenőrzés helyesen jelzi az ffprobe hiányát.
- **Letöltéssel:** a PyAV és az ffmpeg letöltése és SHA-256 ellenőrzése sikeres; az önellenőrzés teljes lánca (ingest, feldolgozás, export, manifest, audit lánc) sikeres.
- **Szándékosan rossz lenyomattal:** a letöltés után a telepítő „File hash is incorrect” hibával megáll, a komponenst nem telepíti, az FCT települ.
- **Eltávolítás:** a program és a letöltött komponensek teljesen törlődnek (a próba az `[UninstallDelete]` hiánya miatt eleinte 312 fájlt hagyott hátra, ezt javítottuk).

**Windows Sandbox próba (tiszta Windows 11, 2026-12-01):** a sandboxban nincs Python, ffmpeg, ffprobe, Tesseract és .NET.
- **Hálózat nélkül** (`pypi.org` nem érhető el): a telepítő komponensek nélkül települ. Az önellenőrzés az ffprobe hiányát jelzi. Az `FCT.exe` a „You must install .NET Desktop Runtime” üzenetet adja, és nem indul. Az eltávolítás 0 fájlt hagy hátra.
- **Hálózattal:** a telepítő letölti és ellenőrzi a PyAV-ot és az ffmpeg-et. A Tesseract és a .NET Desktop Runtime a gépről, csak olvashatóan csatolva volt elérhető (nem a sandbox hozta). Ezzel az önellenőrzés teljes lánca sikeres (8 üzenet, export, manifest, audit lánc), a grafikus felület elindul (FCT-logó, menü, AI menü látható), az eltávolítás után 0 fájl marad.

**Előfeltétel-figyelmeztetés (2026-12-01):** a telepítő a „Készen áll a telepítésre” oldalon ellenőrzi a .NET 10 Desktop Runtime-ot, a Tesseractot és az ffprobe-ot (utóbbit csak akkor, ha a komponens-letöltés nincs kiválasztva), és megnevezi a hiányzókat a letöltési hellyel. A figyelmeztetés nem blokkoló: a felhasználó folytathatja a telepítést. Csendes telepítésnél a hiányzók a telepítési naplóba kerülnek (`Hiányzó előfeltételek:`). Sandbox próba: tiszta Windowson mindhárom hiányzót jelezte; a csatolt előfeltételekkel nem szólt. A párbeszédablakot kézzel nem próbáltuk (a csendes mód a naplót ellenőrzi).

**Következmény a felhasználónak:** tiszta Windowson az FCT működéséhez a **.NET 10 Desktop Runtime** és a **Tesseract** külön telepítendő (a telepítő egyiket sem hozza). Ezt a README-nek és a telepítőnek jeleznie kell. A Tesseract és a .NET sandboxbeli telepítését és a teljesen offline eset valódi (nem csatolt) függőségekkel nem próbáltuk. A szkript URL-jeit és lenyomatait egységteszt hasonlítja össze a `components.json`-nal.
- A választott ffmpeg-build (gyan.dev „essentials”) GPL-es. A telepítő csak kérésre tölti le, ezt nem az FCT terjeszti. LGPL-es build választása esetén a `components.json` és a `.iss` együtt frissítendő.
