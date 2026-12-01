# Layout-felismerés (M3, M9): Signal, WhatsApp és Viber Android

Állapot: M3, 2026-11-29; WhatsApp és Viber: M9, 2026-11-30 (lásd az 5. szakaszt). Forrás: plan.md 6.3 és 9. szakasz. Kód: `src/engine/fct_engine/layout/`, profilok: `profiles/signal/`, `profiles/whatsapp/`, `profiles/viber/`.

> **A legfontosabb korlát:** valódi Signal-felvétel nem állt rendelkezésre. A felismerő **szintetikus, Signal-szerű** képernyőkön készült és mérődött, amelyeket nyilvános képernyőképek alapján közelített modell szerint generáltunk (`tests/synthetic_signal.py`). A felismerő és a generátor ugyanarra a modellre épül, ezért az alábbi számok **felső becslések**. A valódi felületen mért pontosság az M8 benchmark feladata, jogszerűen anonimizált vagy mesterségesen előállított valódi felvételekkel.

## 1. Kimenet

Képkockánként egy `FrameLayout` (`frame_layouts` tábla). Állapotai:

- `supported`: a felület megfelel a profilnak, minden irány ismert.
- `uncertain`: egyes buborékok iránya ismeretlen.
- `unsupported`: nem Signal-felület, nincs buborék.
- `generic`: generikus profil; buborékot nem keres.

Mellette a felület témája, a nézetablak, a fejléc alsó és a beviteli sáv felső határa, valamint figyelmeztetéskódok.

Buborékonként egy observation (`observations`): bbox, irány, csonkoltság (fent/lent), kivágott PNG + SHA-256. Alrégiók (`layout_regions`): szövegsorok, idézet, lábléc, feladócímke, reakció, csatolmány, avatar; képkocka-szinten a dátumelválasztó.

- **Az idézet a buborék alrégiója, nem önálló observation**, így nem olvasható be duplán új üzenetként (plan.md 6.3).
- A `direction` elhelyezkedésből adódik, **nem személyazonosítás** (plan.md 2.). A feladócímke nyers régió, szövegét az M4 olvassa.

## 2. Algoritmus (geometria elsődleges, szín kiegészítő)

1. **Háttér:** a bal és jobb szélső 4 dp-s sáv leggyakoribb színe. A buborékoknak mindig van margója, ezért ez megbízható. Az első változat a teljes kép leggyakoribb színét vette, ami nagy betűméretnél a kék buborékszín lett (mért hiba).
2. **Egyszínű-háttér próba:** a margósávok ≥ 90%-a háttérszínű; különben (tapéta, fénykép, színsáv) `unsupported`.
3. **Fejléc / beviteli sáv:** a felső és alsó tartalomblokk sorvetülete.
4. **Kitöltött felületek:** nem-háttér maszk → **kontúr-alapú lyukkitöltés** → nyitás (9 dp).
   - A lyukkitöltés a buborékban lévő, háttérszínű betűket zárja be. A korábbi morfológiai zárás áthidalta a reakció háttérszínű körvonalát, és összeolvasztotta a buborékkal (mért hiba).
   - A nyitás eltávolítja a vékony szöveget és ikonokat.
5. **Buborék-jelölt:** méret, kitöltöttség (lekerekített téglalap ≈ 0,9), nem reakciónyi elem.
6. **Irány:** margóhoz igazodás. Csonkoltság: a nézetablak szélén egyenes vágás, a nyitás *előtti* maszkon mérve.
7. **Alrégiók** a buborék 2 dp-vel befelé erodált belsejében. Az erodálás a kivágás szélén is hátteret feltételez (`BORDER_CONSTANT=0`); az OpenCV alapbeállítása mellett a szélső oszlop hamis szövegsávot adott (mért hiba).
   - Kitöltőszín: a szélső gyűrűből.
   - Idézet / csatolmány: egyszínű vagy sokszínű vastag terület.
   - Szövegsorok: a kontrasztos pixelek vetülete.
   - Lábléc: az utolsó sor **jobbra zárt**, különálló csoportja. Csak magasság alapján hibás volt, mert az alsó szár nélküli törzssor ugyanakkora, mint az idő.
   - Keskeny buborék (például „OK”, adapter 0.2.0): itt a külön sorban álló lábléc a legszélesebb sor, ezért nem válik le balról. A jobbra zárt utolsó sor ilyenkor akkor lábléc, ha a **bal felének** (az idő számjegyeinek) magassága legfeljebb a legmagasabb törzssor 0,9-szerese (`footer_small_frac`). A kézbesítési pipák magasabbak a számjegyeknél. Ezt a hibát az M5 arany minta tárta fel: a törzs OCR-je „OK
10:15 ✓✓” volt.
   - Feladócímke: eltérő színű vagy telített első sor.
8. **Reakció:** a buborék alsó éléhez tapadó elemek egy kis, helyi küszöbbel. A világos pirula csak ~12 egységgel tér el a háttértől. A buborék 2 dp-es környezete kimarad, mert ott a tömörítés gyűrűzése hamis reakciót adna.
9. **Avatar:** bal oldali kör a bejövő buborék aljánál. Dátumelválasztó: középre igazított, buborékon kívüli rövid szöveg. Az adapter 0.3.0-s változatától (M8 benchmark alapján):
   - az egy sorba eső szavak (legfeljebb 24 dp köz) egy régióba vonódnak, így a „2026. 11. 28.” nem esik két régióra;
   - legalább 14 dp széles;
   - a nézetablak szélét érintő folt nem dátum. A csonkolt dátum OCR-je megbízhatatlan, és ez többnyire egy levágott buborék szilánkja.

## 3. Mérések (számláló / nevező; plan.md 10.)

Mátrix: 3 felbontás (720/1080/1440 px széles) × 2 téma × 3 betűméret (0,85/1,0/1,3) × csoport igen/nem × 2 görgetési helyzet = **72 képernyő**, tömörítés nélkül:

| Mérőszám | Eredmény |
| --- | --- |
| Buborék TP / FP / FN | 402 / 0 / 0 |
| Bbox átlagos / legkisebb IoU | 0,989 / 0,880 |
| Irány helyes | 402 / 402 |
| Csonkoltság helyes | 402 / 402 |
| Idézet | 72 TP, 0 FP, 0 FN |
| Lábléc | 330 TP, 0 FP, 0 FN |
| Feladócímke | 84 TP, 0 FP, 0 FN |
| Reakció | 72 TP, 0 FP, 0 FN |
| Csatolmány | 54 TP, 0 FP, 6 FN (mind 5–9 dp-es csík a nézetablak szélén) |
| Avatar | 60 TP, 0 FP, 0 FN |

Ugyanez **x264-kódolt videóból** (CRF 16, 4:2:0), 128 képkocka (2 téma × csoport igen/nem × 2 felbontás × 16 görgetési pozíció):

| Mérőszám | Eredmény |
| --- | --- |
| Buborék TP / FP / FN | 700 / 0 / 0 |
| Bbox átlagos / legkisebb IoU | 0,990 / 0,947 |
| Irány | 700 / 700 |
| Csonkoltság | 699 / 700 |
| Idézet | 120 TP, 0 FP, 8 FN |
| Lábléc | 597 TP, 0 FP, 17 FN |
| Feladócímke | 180 TP, **4 FP**, 8 FN |
| Reakció | 141 TP, 0 FP, 3 FN |
| Csatolmány | 104 TP, 0 FP, 2 FN |
| Avatar | 176 TP, **2 FP**, 0 FN |

**Ismeretlen felület** (hamis pozitív próba): zajkép, színsávos tesztkép, dokumentumoldal, beállítás-lista kártyákkal, buborék nélküli (Discord-szerű) lista, tapétás chat, fénykép-szerű színátmenet. Eredmény: **mind `unsupported`, 0 buborék**. Fekvő tájolás: `unsupported`.

Futásidő: ~0,39 s / képkocka (1080 × 2400 px, CPU), csak a kiválasztott képkockákon fut.

## 4. Ismert korlátok

- **Validálatlan valódi felületen** (lásd fent). A Signal elrendezése verziónként és eszközönként változhat. A küszöbök a profilban vannak, újrahangolhatók.
- **Nem támogatott:** egyedi háttérkép (tapéta), színátmenetes buborék, fekvő tájolás, kijelzőfotó (perspektíva), nem teljes képernyős kivágás.
- A **10 dp alatti látható buborékszelet** nem ismerhető fel (a 9 dp-es nyitó szűrő eltünteti); ilyen szeletből érdemi információ nem olvasható.
- A **18 dp alatti csatolmány-csík** nem minősül csatolmánynak; a buborék és csonkoltsága ettől még jelölt.
- **Levágott avatar** nem jelölt (félkör nem azonosítható megbízhatóan).
- Levágott tetejű buboréknál **nincs feladócímke**, levágott aljúnál **nincs lábléc** (épp az a rész hiányzik).
- Két **azonos témájú chat** közti váltás a képkocka-kiválasztásban gapként jelenik meg (M2); a layout ezt nem módosítja.
- A tömörítés után mért kis hibák (4 téves feladócímke, 2 téves avatar) nem lettek tovább hangolva szintetikus adatra; valódi felvételeken kell újramérni.
- Automatikus profilfelismerés nincs: a profil kézzel választandó (`--profile signal-android`).

## 5. WhatsApp és Viber Android (M9)

> **Ugyanaz a korlát, mint Signalnál:** valódi WhatsApp- és Viber-felvétel nem állt rendelkezésre. A felismerők **szintetikus, nyilvános képernyőképek alapján közelített** felületen készültek és mérődtek (`tests/synthetic_messengers.py`), ezért az alábbi számok **felső becslések**.

### 5.1 Felépítés

A két adapter (`whatsapp_android.py`, `viber_android.py`) a Signal-adapter módszerét használja. Az eltéréseket konfigurációs kapcsolók írják le, amelyek a Signal-alapértékben **kikapcsoltak**, így a Signal-adapter viselkedése nem változott (regresszió: [BENCHMARK.md](BENCHMARK.md)).

| Kapcsoló | WhatsApp | Viber | Mit old meg |
| --- | --- | --- | --- |
| `wallpaper_open_dp` | 4 | – | A mintás „doodle” tapéta vékony vonalait eltávolítja a maszkból (0 értékű képszegéllyel, páratlan méretű elemmel). |
| `detach_open_dp` | 30 | – | Egy tapétavonal a buborékhoz kötheti a reakció-pirulát. A nagy komponensből oszloponként csak a 30 dp-es nyitás „magjának” sortartománya marad (± 2 dp), és csak akkor, ha a mag a komponens legalább fele. |
| `header_solid` | igen | – | Tömör, színes fejléc. A fejléc a lyukkitöltés előtt kimarad; a nézetablak első és utolsó sora a kitöltés idejére zárt, hogy a szélen levágott buborék sötét idézete se „nyissa ki” a buborékot. |
| `footer_inline` | igen | – | Az idő az utolsó sor végén áll. A törzssor befoglalója a lábléc előtti rész; az OCR a törzs kivágásán a lábléc területét letakarja. |
| `footer_outside` | – | igen | Az idő a buborékon kívül áll. Az observation befoglalója (a forráskivágás) a buborékot és az időt együtt tartalmazza. |
| `date_pill` | igen | igen | A középre igazított, kétoldalt szabad, alacsony kitöltött felület dátum-pirula, nem buborék (a szélen levágva sem). |

A közös magban az M9-mérések nyomán további, csak tapétás profilban érvényes óvintézkedések vannak:
- a 2,5 dp-nél keskenyebb „szövegsor” és lábléc-csoport nem számít (a buborék széléhez tapadó mintamaradék);
- a komponens tetején és alján a legszélesebb sor 30%-ánál keskenyebb sorok levágódnak (két buborék közti résben ülő minta „hídcsonkja”);
- a lyukkitöltés a tapétaszűrés előtti maszk zárt lyukait is hozzáadja, ha azok egy buborékméretű komponensen belül vannak. A világos idézetdobozt csak a buborék keskeny kerete zárja körbe, és ezt a szűrés felnyithatja (M9 harmadik kör).

Dátumbuborék (`date_pill`): az OCR-doboz a buborék belső része (vízszintesen fél magasság, függőlegesen negyed magasság beljebb), mert a lekerekített szél a Tesseractnál szemetet ad. Dátumbuboréknak csak legalább 0,6 kitöltési arányú felület számít; a középre eső, csak időt tartalmazó sor nem az.

Általános szabály minden profilra: ha egy jelöltet csak azért fogadtunk el, mert a nézetablak széléhez ér (a teljes buborék legkisebb magasságánál alacsonyabb), akkor az csonkolt darab.

### 5.2 Mérés (layout, tömörítés nélkül)

Mátrix adapterenként: 3 felbontás × 2 téma × 4 (betűméret, csoport, görgetés) × magyar/angol szöveg = **48 képernyő**.

| Mérőszám | WhatsApp | Viber |
| --- | --- | --- |
| Buborék TP / FP / FN | 282 / 0 / 0 | 264 / 0 / 2 (két 10–11 dp-es szélső szelet) |
| Bbox átlagos / legkisebb IoU | 0,990 / 0,960 | 0,991 / 0,972 |
| Irány helyes | 282 / 282 | 264 / 264 |
| Csonkoltság helyes | 282 / 282 | 264 / 264 |
| Idézet | 48 TP, 0 FP, 0 FN | 48 TP, 0 FP, 0 FN |
| Lábléc | 259 TP, 0 FP, 5 FN | 246 TP, 0 FP, 0 FN |
| Feladócímke | 54 TP, 0 FP, 6 FN | 36 TP, 0 FP, 12 FN |
| Reakció | 60 TP, 0 FP, 0 FN | – (nincs modellezve) |
| Csatolmány | 42 TP, 0 FP, 0 FN | 36 TP, 0 FP, 0 FN |
| Avatar | – (nincs) | 48 TP, 0 FP, 0 FN |

A kimaradt lábléc és feladócímke mind csonkolt buborékon van: a levágott első / utolsó sort szándékosan nem jelöljük címkének / láblécnek (konzervatív, mint Signalnál). Ismeretlen felületen (6 idegen képernyő) mindkét adapter `unsupported`. A „tapétás chat” Signal-felület mintás háttérrel kivétel: a WhatsApp-adapter ezt chatfelületként dolgozza fel, mert a messenger megállapítása a vizsgáló profilválasztása.

A teljes lánc mérése videón: [BENCHMARK.md](BENCHMARK.md).

### 5.3 Korlátok (M9)

- **Validálatlan valódi felületen.** A modellek eltérhetnek a valódi alkalmazásoktól (verzió, eszköz, betűkészlet).
- **WhatsApp:** fényképes egyedi tapéta `unsupported`. Rendszerüzenet, hangüzenet, matrica és szavazás nincs modellezve.
- **Viber:** reakció, egyedi háttér és közösségi nézet nincs modellezve. A feladócímke a buborékon belül van modellezve.
- Automatikus profilfelismerés továbbra sincs: a profilt kézzel kell választani (`--profile whatsapp-android` / `viber-android`, illetve a GUI profillistája).
