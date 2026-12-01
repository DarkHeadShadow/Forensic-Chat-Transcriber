# ADR 0004 – Opcionális AI OCR helyi futtatóval (M10)

- **Állapot:** Elfogadva (2026-12-01, felhasználói jóváhagyás)
- **Dátum:** 2026-12-01
- **Forrás:** plan.md 13., 14. szakasz és M10; ADR 0003 (offline működés)

## Kontextus

Az M10 a MiniCPM-OCR(-HUN) modellhez kér külön adaptert. A modell ezen a gépen GGUF formában, a helyi **Ollama** futtatón van (a `MINICPM_OCR_HUN` projekt is így futtatja CPU-n). Az Ollama egy helyi HTTP-szerver a `127.0.0.1:11434` címen.

Az ADR 0003 szerint a motor nem importálhat hálózati modult, és a generatív AI „csak opcionális, helyi, hálózat nélküli adapterként” használható. A helyi futtató elérése loopback TCP-kapcsolat. A gép ezzel nem küld adatot másik gépre, a modul viszont hálózati könyvtár (urllib).

## Döntés

1. **Az AI-adapter a helyi futtatót loopback HTTP-n éri el** (`fct_engine/ai/local_endpoint.py`, csak standard könyvtár). Más futtatóhoz nem kötjük: a llama.cpp is HTTP-szerver, beágyazott Python-futtató (torch, llama-cpp-python) pedig új, nagy függőséget hozna.
2. **Csak loopback cím.**
   - Elfogadott: `127.0.0.0/8`, `::1`, és a `localhost`, amelyet a program DNS-feloldás nélkül a `127.0.0.1` címre cserél.
   - Bármely más név vagy cím hiba.
   - A program kikapcsolja a proxyt (az üres `ProxyHandler` miatt a környezeti `HTTP_PROXY` nem hat), és tiltja az átirányítást.
   - A válasz méretét és idejét korlátozza.
3. **Egyetlen kivétel az ADR 0003 importtilalma alól.**
   - Csak a `local_endpoint.py` importálhat urllib-et (`tests/integration/test_m8_offline.py`: `NETWORK_ALLOWED`).
   - A CLI és az IPC worker az AI-modult **lustán** tölti be, így a hagyományos lánc folyamatában az `urllib.request` és a `http.client` be sem töltődik. Ezt külön teszt ellenőrzi.
4. **Modellt nem töltünk le.**
   - Ha a modell nincs a helyi futtatón, a program `ai_model_not_found` hibát ad, és nem küld `pull` kérést.
   - A modell azonosítója a futtató által közölt SHA-256 lenyomat. Minden javaslat rögzíti, a futás auditeseménye is.
5. **Az AI csak kifejezett kérésre fut** (`ai …` CLI parancs, `ai_*` IPC parancs, a GUI-ban alapból kikapcsolt kapcsoló). A hagyományos feldolgozás (`process`) soha nem hívja.

## Következmények

- (+) A chat tartalom (a kivágás) nem hagyja el a gépet. Nincs új Python-függőség, és a hagyományos lánc változatlan.
- (−) A loopback porton bármely helyi folyamat válaszolhat. A modell azonosítása a futtató közlésén alapul (a GGUF-fájl független hash-ellenőrzése még hiányzik). Ezt a gép kezelője felügyeli.
- (−) Air-gapped telepítésnél az Ollamát és a modellt külön, kézzel kell telepíteni. Az FCT csomag egyiket sem tartalmazza.
- Ellenőrzés: `tests/unit/test_ai_m10.py` (loopback-szabály, proxy, átirányítás, méret, időkorlát), `tests/integration/test_m8_offline.py`, `tests/integration/test_m10_minicpm.py` (valódi modell).
