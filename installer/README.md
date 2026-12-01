# Telepítő

Inno Setup alapú telepítő – csak jóváhagyott csomagolásnál (M8). Ikon: `assets/icons/FCT.ico` (`SetupIconFile`), lásd [docs/BRANDING.md](../docs/BRANDING.md) B9. Automatikus publikálás nincs.

A `FCT.iss` forgatókönyv (ADR 0005, docs/COMPONENTS.md) **le van fordítva (2026-12-01), de a telepítés és a letöltési lépés nincs kipróbálva** (VM-es teszt, kézi lépés). A PyAV és az ffmpeg letöltése alapból kikapcsolt, kérésre történik, és SHA-256-tal ellenőrzött.
