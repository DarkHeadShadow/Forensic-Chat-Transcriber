# Külön telepítendő komponensek (PyAV, FFmpeg)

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
- A telepítő forgatókönyve elkészült: [installer/FCT.iss](../installer/FCT.iss). **Lefordítva** (Inno Setup 6, 2026-12-01; a felhasználó jóváhagyta): `dist/FCT-0.1.0a1-setup.exe`, SHA-256 `56ed4483…1a8f`. **A telepítést és a letöltési lépést még nem próbáltuk ki**: ez a VM-es telepítési teszt, kézi lépés. A szkript URL-jeit és lenyomatait egységteszt hasonlítja össze a `components.json`-nal.
- A választott ffmpeg-build (gyan.dev „essentials”) GPL-es. A telepítő csak kérésre tölti le, ezt nem az FCT terjeszti. LGPL-es build választása esetén a `components.json` és a `.iss` együtt frissítendő.
