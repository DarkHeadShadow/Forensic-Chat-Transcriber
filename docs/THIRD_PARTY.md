# Harmadik féltől származó komponensek és licencek

Előállítva: 2026-12-31 · `scripts/generate_sbom.py` · fct_engine 0.1.0a1 · SBOM: [sbom/fct-sbom.cdx.json](sbom/fct-sbom.cdx.json) (SHA-256 `82965c0b01daa973…`)

> A licencadat a komponensek saját metaadata; ez nem jogi vélemény. A „FIGYELMET IGÉNYEL” tételekről terjesztés előtt emberi (jogi) döntés szükséges.

## Külső programok, modellek, keretrendszer

| Komponens | Verzió | Licenc | Megjegyzés |
| --- | --- | --- | --- |
| ffprobe / ffmpeg (külső program) | ffprobe version 9.0.2-essentials_build-www.gyan.dev Copyright (c) 2007-2026 the FFmpeg developers | GPL-3.0 (a gyan.dev „essentials” build) | FIGYELMET IGÉNYEL: terjesztéshez LGPL build vagy jogi döntés |
| CPython értelmező és standard könyvtár (python/) | 3.13 | PSF-2.0 | licencszöveg: python/LICENSE.txt |
| FFmpeg az OpenCV-ben (opencv_videoio_ffmpeg DLL) | 9.0.2 | LGPL-2.1-or-later | licencszöveg: site/cv2/LICENSE-3RD-PARTY.txt; benne libvpx, aom, OpenH264-illesztés |
| OpenBLAS és GCC futtatókönyvtárak (numpy.libs) | a numpy kerékcsomag szerint | BSD-3-Clause; GPL-3.0 with GCC exception | licencszöveg: site/numpy-*.dist-info/licenses/ |
| x264 | b35605ac | GPL-2.0-or-later | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| x265 | 4.3 | GPL-2.0-or-later | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| LAME (bwlame) | 3.101.0 | LGPL-2.0-or-later | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libiconv | 1.19 | LGPL-2.1-or-later | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| dav1d | 1.5.4 | BSD-2-Clause | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| SVT-AV1 | 4.2.0 | BSD-3-Clause-Clear | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libvpx | 1.17.0 | BSD-3-Clause | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libwebp | 1.6.0 | BSD-3-Clause | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libvmaf | 3.2.1 | BSD-2-Clause-Patent | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| Opus | 1.6.1 | BSD-3-Clause | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libpng | 1.6.58 | libpng-2.0 | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libvpl | 2.16.0 | MIT | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| zlib | MSYS2 | Zlib | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| libgcc, libstdc++, winpthread | MSYS2 | GPL-3.0 with GCC exception; MIT | a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve |
| FFmpeg a PyAV-ban (beépített) | 9.0.2 | saját bevallás: LGPL version 3 or later | GPL-es könyvtárakkal épült (--enable-libx265 --enable-libx264); a PyAV-os csomag egésze GPL-3.0 (licenses/) |
| Tesseract OCR (külső program) | 5.5.3 | Apache-2.0 | – |
| Tesseract nyelvi adatok (hun, eng, osd; tessdata_fast) | lásd docs/DEPENDENCIES.md | Apache-2.0 | modell-lenyomatok a profilban rögzítve |
| .NET 10 Desktop Runtime (FCT.exe futtatása) | 10.0.x | MIT | keretrendszer-függő FCT.exe; NuGet csomag nincs |
| PaddleOCR / PaddlePaddle (opcionális, külön környezet) | 3.7.0 / 3.3.1 | Apache-2.0 | csak összehasonlító motor; nem része az alpha csomagnak |
| FCT arculati csomag (assets/) | jóváhagyott | saját készítésű, AI-val generált; az Apache-2.0-tól elkülönítve | változatlan, SHA256SUMS szerint ellenőrzött |
| Ollama (opcionális, külső program; M10) | 0.40.17 | MIT | nem része a csomagnak; csak loopback címen érjük el (ADR 0004) |
| MiniCPM-OCR 1.0 GGUF modell (opcionális; M10) | Q4_K_M, lenyomat `1e5957df…` | Apache-2.0 (OpenBMB) | nem része a csomagnak; az FCT nem tölti le |

## Python csomagok

| Hatókör | Csomag | Verzió | Licenc (metaadat) |
| --- | --- | --- | --- |
| runtime | av | 19.0.2 | BSD-3-Clause |
| runtime | numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| runtime | opencv-python-headless | 5.1.0.95 | Apache Software License |
| dev | ast_serialize | 0.13.1 | MIT |
| dev | colorama | 0.4.6 | BSD License |
| dev | iniconfig | 2.3.1 | MIT |
| dev | librt | 0.17.0 | MIT |
| dev | mypy | 2.4.1 | MIT |
| dev | mypy_extensions | 1.2.0 | MIT |
| dev | packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| dev | pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| dev | pillow | 13.0.0 | MIT-CMU |
| dev | pluggy | 1.7.0 | MIT License |
| dev | Pygments | 2.21.0 | BSD-2-Clause |
| dev | pytest | 9.2.0 | MIT |
| dev | ruff | 0.17.6 | MIT |
| dev | typing_extensions | 4.16.0 | PSF-2.0 |

`runtime`: a motor futásához szükséges (tranzitívan); `dev`: csak fejlesztéshez/teszthez, nem része a terjesztésnek.
