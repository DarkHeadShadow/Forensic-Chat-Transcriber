# Benchmark-módszertan (M8)

Követelmény: plan.md 10. szakasz. Futtató: [benchmark/run_e2e_benchmark.py](../benchmark/run_e2e_benchmark.py). Jelentések: [benchmark/reports/](../benchmark/reports/).

## 1. Adatkészlet (`e2e-v1`)

- **30 videó**, determinisztikus magokból (8000–8029). A magok elkülönülnek a fejlesztés közben használtaktól.
- **Videónként változik:**
  - felbontás (720 / 1080 / 1440 px széles, 9:20);
  - téma (világos/sötét);
  - betűméret (0,85 / 1,0 / 1,3);
  - csoportos beszélgetés;
  - magyar ékezetes vagy angol szöveg;
  - idézet, reakció, csatolmány, relatív dátum;
  - teljes dátum (két nap);
  - két egymás utáni azonos „OK”;
  - görgetési minta: le, le-fel, megállásokkal, gyors.
- **Felosztás videónként:** a sorszám szerinti minden harmadik videó **vak** (10 videó), a többi **hangolási** (20 videó). Egy videó képkockái soha nem kerülnek két részbe; duplikált képkocka nem önálló minta.
- **Ground truth:** a generátor képkockánként megadja, melyik üzenet buboréka látszik, hol és mennyire.
  - Üzenetenként tartalmazza: szöveg, sorrend, irány, idő, dátum, látható képkocka-intervallum, „teljesen látszott-e”, „látszott-e a lábléc”.
  - Mentés: `benchmark/ground_truth/e2e-v1/`; a leíró: `benchmark/manifest/e2e-v1.json` (magok, paraméterek, videó-SHA-256).
- **Minőségi szint:** a ground truth gépi („single-source synthetic”). A plan.md szerinti két független emberi ellenőrző a valódi gold mintáknál kötelező; ilyen minta jelenleg nincs.

## 2. Párosítás: forrás alapján, nem szöveg alapján

A rekonstruált üzenet minden forrás-observationjét a saját képkockája igazság-buborékaihoz rendeljük (IoU ≥ 0,5). Ebből:

| Fogalom | Meghatározás |
| --- | --- |
| tiszta találat | az üzenet pontosan egy igazi üzenethez tartozik, és az az igazi csak ehhez |
| téves összevonás | egy rekonstruált üzenetben több igazi |
| téves szétválasztás | egy igazi több rekonstruált üzenetben |
| hamis üzenet | igazihoz nem rendelhető üzenet |
| kimaradt | az igazi nincs egyetlen rekonstruált üzenetben sem |

A recall két nevezővel készül:
- a **kiválasztott képkockákon** látott igaziak – ez a rekonstrukció és az OCR mérése;
- a **videóban bárhol** látott igaziak – ez a képkocka-kiválasztást is méri.

## 3. Mérőszámok

| Mérőszám | Számítás |
| --- | --- |
| Precision / recall | tiszta találat / rekonstruált üzenet; tiszta találat / igazi |
| Téves összevonás / szétválasztás | arány a rekonstruált, illetve az igazi üzenetekhez |
| Sorrend | a tiszta találatok egymást követő párjai közül hány van helyes sorrendben |
| Irány | a tiszta találatok közül hány irányhelyes |
| Idő | a látható láblécű tiszta találatok közül hány idő egyezik (óra:perc) |
| Dátum | teljes dátumnál a normalizált nap egyezése |
| CER / WER | Unicode NFC; nyers és normalizált külön; csak teljesen látott (és külön a csak részben látott) üzenetekre; összegzés karakterhibák / karakterek szerint |
| Forráslefedettség | azon üzenetek aránya, amelyek minden forrás-kivágása megvan és hash-ellenőrzött |
| Két azonos „OK” | a videók közül hányban maradt mindkettő külön, tiszta találatként |
| Idő, memória | videónkénti futásidő; csúcs-munkakészlet, külön folyamatban mérve |

Minden aránynál szerepel a számláló, a nevező és a 95%-os Wilson-intervallum. A kis minta miatt a ritka hibák aránya nem igazolható megbízhatóan; a jelentés ezért nem állít általános forenzikai validáltságot.

## 4. Eljárás

1. **Hangolás:** csak a hangolási részen (`--split tuning`). Az itt talált hibák javítása után újramérés.
2. **Vak mérés:** a végső kóddal, egyszer, a teljes készleten (`--split all`). A vak részt a hangolás alatt nem futtattuk.
3. A release gate (`scripts/release_gate.py`) a teljes futás `all` összesítését veti össze a célértékekkel.

## 5. Eredmény (2026-11-30)

Jelentés: [benchmark/reports/e2e-2026-11-30.md](../benchmark/reports/e2e-2026-11-30.md).
- **Vak részhalmaz (10 videó, 137 üzenet):** minden mérőszám 100%, CER 0,19%.
- **Teljes készlet (30 videó, 414 üzenet):** recall és precision 100%, téves összevonás 0/414 (CI 0–0,9%), CER 0,13%, csúcsmemória 159 MiB.

A hangolási részen talált hibák listája a STATUS.md M8 szakaszában van.

## 5. Korlátok

- A generátor és a layout-felismerő ugyanarra a felület-modellre épül, ezért az eredmény **felső becslés**.
- Valódi Signal-felvételen mért pontosság ebből nem állítható.
- A betűk Windows rendszerbetűk; az Android Roboto nem mérhető.
- A tömörítés egyféle (x264, CRF 16). Erősebb tömörítés, kijelzőfotó és perspektíva nincs a készletben.
