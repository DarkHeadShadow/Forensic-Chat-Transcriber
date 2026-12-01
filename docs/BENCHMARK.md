# Benchmark-módszertan (M8, M9)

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

## 6. Korlátok

- A generátor és a layout-felismerő ugyanarra a felület-modellre épül, ezért az eredmény **felső becslés**.
- Valódi Signal-felvételen mért pontosság ebből nem állítható.
- A betűk Windows rendszerbetűk; az Android Roboto nem mérhető.
- A tömörítés egyféle (x264, CRF 16). Erősebb tömörítés, kijelzőfotó és perspektíva nincs a készletben.

## 7. M9: WhatsApp és Viber (2026-11-30)

Adapterenként külön készlet (plan.md M9), azonos módszertannal (1–4. pont):

| Készlet | Messenger / profil | Magok | Jelentés |
| --- | --- | --- | --- |
| `e2e-whatsapp-v1` | `whatsapp-android` | 9000–9029 | [e2e-whatsapp-2026-11-30.md](../benchmark/reports/e2e-whatsapp-2026-11-30.md) |
| `e2e-viber-v1` | `viber-android` | 9500–9529 | [e2e-viber-2026-11-30.md](../benchmark/reports/e2e-viber-2026-11-30.md) |

Futtatás: `benchmark/run_e2e_benchmark.py --messenger whatsapp|viber`. A generátor: `tests/synthetic_messengers.py`. A WhatsApp-felvételen a tapéta a képernyőhöz rögzített (nem görög), ahogy a valódi alkalmazásban. A teljes dátum hónapnévvel szerepel (`2026. november 28.`, `November 28, 2026`, `28 November 2026`).

### Eredmény

| Mérőszám | WhatsApp hangolási (20) | WhatsApp **vak** (10) | Viber hangolási (20) | Viber **vak** (10) | Cél |
| --- | --- | --- | --- | --- | --- |
| Üzenet-recall | 99,2% (261/263) | **91,4% (117/128)** | 100% (269/269) | **87,5% (112/128)** | >98% |
| Precision | 98,5% | 81,8% | 100% | 75,2% | – |
| Téves összevonás | 0/265 | **3/143 (2,1%)** | 0/269 | 0/149 | <0,1% |
| Téves szétválasztás | 0,8% | 8,6% | 0% | 12,5% | – |
| Sorrend / irány | 100% / 100% | 100% / 100% | 100% / 100% | 100% / 100% | >99% |
| Idő (látható lábléc) | 97,3% | 98,3% | 98,5% | 99,1% | – |
| Teljes dátum | 97,6% | 96,6% | 98,7% | 100% | – |
| CER (teljesen látott) | 0,56% | 0,75% | 0,29% | 0,28% | <2% |
| Forráslefedettség | 100% | 100% | 100% | 100% | 100% |
| Csúcsmemória | 246 MiB | 238 MiB | 162 MiB | 158 MiB | – |

**Értékelés:** a vak részhalmazon a recall- és a téves összevonási cél **nem teljesül**. A hangolási eredmény tehát a hangolási készletre illeszkedett, és nem általánosítható. Ezt a vak mérés pontosan a céljának megfelelően mutatta ki. A vak hibák nem a layout-felismerésből erednek (a hamis és a kimaradt buborék 0), hanem a rekonstrukció OCR-hibatűréséből:

1. **Gyengén igazolt illesztés** (WhatsApp, vak 5. videó): egy illesztést csak egy szöveg nélküli csonkolt darab „igazolt” (pontszám 0,1), így a már meglévő üzenetek rossz helyre, másodszor is bekerültek. Ebből lett 2 téves összevonás és 8 szétválasztás.
2. **OCR-időhiba** („11:31” helyett „1:31”): kemény idő-ellentmondást, így szegmenshatárt okoz (WhatsApp és Viber).
3. **OCR-karaktercsere** („ő” helyett „6”): a sorhasonlóság a 0,85-ös küszöb alá kerül (Viber, vak 23. videó, 4 szegmens).

**Módszertani megjegyzés:** a vak részhalmaz hibáit a diagnózis során megvizsgáltuk. Ha ezek alapján javítunk, a független méréshez **új vak készlet** kell (`e2e-*-v2`, új magokkal); a jelenlegi vak eredmény onnantól nem független.

**Signal-regresszió** (plan.md M9: kötelező): az `e2e-v1` teljes készlet újrafuttatva a végső kóddal; minden pontossági mérőszám azonos az M8-jelentéssel (recall/precision 100%, 0 téves összevonás, CER 0,13%), csak a futásidő és a memória tér el ±1%-kal.

## 8. M9 második kör (2026-12-01)

A v1 vak hibaosztályainak javítása (lásd 7. szakasz): illesztéshez tartalmi bizonyíték kell; az elveszett vezető számjegyű idő nem ellentmondás; ékezet nélküli szövegösszevetés; az üzenet ideje a nézetek többségi ideje. Emellett három layout-javítás: a Viber külső idejének keresése, a WhatsApp-törzsszöveg téves feladócímke-minősítése, valamint a levágott első sor kezelése. A független méréshez új, sosem futtatott készletek készültek: `e2e-whatsapp-v2` (magok 9100–9129) és `e2e-viber-v2` (9600–9629), `--dataset-version v2`.

| Mérőszám | WhatsApp v2 hangolási (20) | WhatsApp v2 **vak** (10) | Viber v2 hangolási (20) | Viber v2 **vak** (10) | Cél |
| --- | --- | --- | --- | --- | --- |
| Üzenet-recall | 99,3% (265/267) | **96,5% (137/142)** | **94,4% (254/269)** | **93,2% (123/132)** | >98% |
| Téves összevonás | 0/269 | **0/145** | 0/293 | **0/141** | <0,1% |
| Téves szétválasztás | 0,8% | 2,8% | 5,6% | 6,8% | – |
| Irány / sorrend | 100% / 100% | 100% / 100% | 100% / 100% | 100% / 100% | >99% |
| Idő (látható lábléc) | 98,9% | 98,5% | 96,5% | 99,2% | – |
| CER (teljesen látott) | 0,13% | 0,64% | 0,27% | 0,21% | <2% |
| Forráslefedettség | 100% | 100% | 100% | 100% | 100% |

Jelentések: [e2e-whatsapp-v2-2026-12-01.md](../benchmark/reports/e2e-whatsapp-v2-2026-12-01.md), [e2e-viber-v2-2026-12-01.md](../benchmark/reports/e2e-viber-v2-2026-12-01.md).

**Értékelés:**
- A téves összevonás mindkét messengeren megszűnt; ez a legsúlyosabb hibafajta, mert két üzenetet egynek mutatna.
- A **WhatsApp** független vak recallja 91,4%-ról 96,5%-ra javult, a 98%-os célt nem éri el.
- A **Viber** az új készlet *hangolási* részén is csak 94,4%-os: a Viber-modell a v1 készletre illeszkedett. A v2 hangolási részén további hangolás lehetséges; ezt követően a független méréshez ismét új vak készlet (v3) kell.
- A maradék hibák mind téves szétválasztások: a beszélgetés több szegmensre esik, minden üzenet megmarad, és a szegmensek összekapcsolása vizsgálói döntés.

**Signal-regresszió:** a második kör első változata egy Signal-videót (27) két szegmensre bontott (lásd STATUS). A javítás után a teljes `e2e-v1` minden pontossági mérőszámban ismét azonos az M8-cal: [e2e-2026-12-01.md](../benchmark/reports/e2e-2026-12-01.md).

## 9. M9 harmadik kör (2026-12-01)

**Hangolás csak a v2 *hangolási* részén.** Javítások:
- a Viber dátumbuborék belső dobozának olvasása, és a csak időt tartalmazó buborék kizárása a kitöltési arány alapján;
- az eltérő dátum gyenge (0,1) illesztési jel, nem tiltás;
- a világos WhatsApp-idézetdoboz lyukainak keresése a tapétaszűrés előtti maszkon (`_add_enclosed_holes`);
- a levágott utolsó sor kezelése.

A v2 hangolási rész eredménye mindkét messengeren 100%-os recall, 0 összevonás. A v2 vak rész nem változott: WhatsApp 96,5%, Viber 93,2%. Ez fejlesztési információ, a véglegesített v2-jelentések a második kör állapotát mutatják.

**Független mérés:** új, sosem futtatott `e2e-whatsapp-v3` (magok 9200–9229) és `e2e-viber-v3` (9700–9729) készleten, egyetlen futással, `--dataset-version v3`. A v3 készleten nem történt hangolás, ezért mind a 30 videó független. A „hangolási/vak” felosztás itt csak a jelentés formátuma.

| Mérőszám | WhatsApp v3 (30) | Viber v3 (30) | Cél |
| --- | --- | --- | --- |
| Üzenet-recall | **96,3% (387/402; CI 93,9–97,7%)** | **98,0% (394/402; CI 96,1–99,0%)** | >98% |
| Téves összevonás | **0/417** | **0/410** | <0,1% |
| Téves szétválasztás | 3,7% (15/402) | 2,0% (8/402) | – |
| Irány / sorrend | 100% / 100% | 100% / 100% | >99% |
| Idő (látható lábléc) | 99,0% | 98,0% | – |
| Teljes dátum | 98,5% | 98,6% | – |
| CER (teljesen látott) | 0,19% | 0,08% | <2% |
| Forráslefedettség | 100% | 100% | 100% |

Jelentések: [e2e-whatsapp-v3-2026-12-01.md](../benchmark/reports/e2e-whatsapp-v3-2026-12-01.md), [e2e-viber-v3-2026-12-01.md](../benchmark/reports/e2e-viber-v3-2026-12-01.md).

**Értékelés:**
- Téves összevonás három független készleten (v1 vak a második kör után, v2, v3) sem fordult elő.
- A **Viber** független recallja 93,2%-ról 98,0%-ra javult, és eléri a célt. A CI alsó határa (96,1%) viszont a cél alatt van.
- A **WhatsApp** független recallja 96,3%, nem javult (v2 vak: 96,5%), és a célt nem éri el.
- Minden maradék hiba **szegmenstörés**. A WhatsAppnál 3 videó (2, 25, 29), a Vibernél 2 videó (15, 22) esik két szegmensre. A szegmenshatáron mindkét oldalon megjelenő üzenet kétszer szerepel, ezt méri a téves szétválasztás. Üzenet nem veszik el (kimaradt: 0), a szegmensek összekapcsolása vizsgálói döntés.
- A v1→v2→v3 sorozat azt mutatja, hogy a hangolási részen elért javulás csak részben általánosít. A szintetikus generátorra tovább hangolni nem hatékony; a következő érdemi lépés a valódi felvételen végzett mérés.

**Signal-regresszió:** a teljes `e2e-v1` minden pontossági mérőszámban azonos az M8-cal: recall 100%, 0 összevonás, CER 0,13%. A futás csak időadatokban tér el, ezért a véglegesített jelentés maradt.
