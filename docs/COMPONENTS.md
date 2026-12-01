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

A telepítő még nem készült el (Inno Setup, külön jóváhagyás). A `components.json` lenyomatai **még üresek**: a rögzítésük a kiadás előtti karbantartói lépés (a letöltést és a hash-számítást külön jóváhagyás után kell elvégezni).
