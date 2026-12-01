# Telepítő

Inno Setup alapú telepítő – csak jóváhagyott csomagolásnál (M8). Ikon: `assets/icons/FCT.ico` (`SetupIconFile`), lásd [docs/BRANDING.md](../docs/BRANDING.md) B9. Automatikus publikálás nincs.

A telepítő a hiányzó külső előfeltételekre (.NET 10 Desktop Runtime, Tesseract, ffprobe) figyelmeztet. A `FCT.iss` forgatókönyv (ADR 0005, docs/COMPONENTS.md) **le van fordítva és a fejlesztői gépen kipróbálva (2026-12-01)**: telepítés komponensek nélkül és letöltéssel, rossz lenyomat elutasítása, teljes eltávolítás. Tiszta VM-ben és offline még nem próbáltuk (kézi lépés). A PyAV és az ffmpeg letöltése alapból kikapcsolt, kérésre történik, és SHA-256-tal ellenőrzött.
