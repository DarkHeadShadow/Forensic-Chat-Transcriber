# ADR 0003 – Offline működés és hálózati tilalom

- **Állapot:** Elfogadásra javasolt (M0)
- **Dátum:** 2026-11-29
- **Forrás:** plan.md 1., 8. és 14. szakasz; FCT-arculati-integracio.md 7. pont

## Kontextus

A feldolgozott anyag bizonyíték és személyes adat. Bármilyen kimenő adatforgalom adatvédelmi és bizonyítékkezelési kockázat.

## Döntés

1. **Futásidőben nincs külső adatforgalom:** nincs telemetria, automatikus frissítés, automatikus modellletöltés vagy felhő-OCR.
2. Hálózatot kizárólag a **fejlesztés** során, jóváhagyott függőségek letöltésére használunk; kiadáshoz lockolt, hash-ellenőrzött **offline wheelhouse** és NuGet csomagforrás készül.
3. Az FFmpeg csak fájl bemenetet kaphat; hálózati protokollok (http, rtmp stb.) tiltottak (`-protocol_whitelist file` jellegű korlátozás, M2).
4. Az OCR-motorok (Tesseract, később PaddleOCR) helyben futnak; a nyelvi/modelladatok hash-e az auditba kerül.
5. A grafikus erőforrások (ikon, logó) a programba ágyazva, internet nélkül érhetők el.
6. Generatív AI (MiniCPM, Ollama, Whisper) az M10 AI kapuig nem használható, és utána is csak opcionális, helyi adapterként. A helyi futtató loopback elérését az ADR 0004 szabályozza: csak `127.0.0.1` / `::1`, kifelé nincs adatforgalom.

## Következmények

- (+) Air-gapped gépen is használható; nincs adatkiáramlási csatorna.
- (−) A függőségek frissítése manuális, dokumentált folyamat.
- Ellenőrzés: `scripts/verify-offline.ps1` (M8-ban implementálandó; jelenleg szándékosan sikertelen kóddal tér vissza).
