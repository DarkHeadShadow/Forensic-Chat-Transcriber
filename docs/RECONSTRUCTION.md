# Beszélgetés-rekonstrukció (M5)

Ez a dokumentum az M5 mérföldkő rekonstrukciós algoritmusát írja le: hogyan áll össze a kiválasztott képkockák buborékaiból egy rendezett, forrásokkal visszakereshető üzenetsor. Követelmények: plan.md 6.5 és 9. szakasz (M5), valamint a 13. szakasz (példák és határesetek).

Kód: `src/engine/fct_engine/reconstruction/align.py` (tiszta algoritmus, adatbázis nélkül) és `reconstruction/pipeline.py` (feladat, betöltés, tárolás).

## 1. Alapelvek

1. **A szöveg önmagában soha nem von össze.** Két egymás utáni, azonos szövegű és idejű „OK” buborék két üzenet marad. Az összevonásról a geometria dönt (görgetés, relatív pozíció, láthatóság); a szöveg csak összeférhetőségi feltétel.
2. **Bizonytalanság → review, nem csendes döntés.** Kétértelmű illesztésnél az érintett üzenetek `ambiguous_alignment` jelzést kapnak, és `needs_review` állapotba kerülnek.
3. **Minden megfigyelés forrás marad.** Minden observation pontosan egy üzenet forrása (`message_sources`): `primary` (a legteljesebb nézet), `partial` (csonkolt darab) vagy `repeat_view` (ismételt teljes nézet). Nincs eldobott és nincs kétszer felhasznált megfigyelés.
4. **Folytonosság nélkül nincs összevonás.** Vágás, chatváltás, M2-hiány vagy nem támogatott felület után új szegmens nyílik; a szegmenshatár `gaps` rekordként (`reason = segment_break`) rögzül. Két szegmens összekapcsolása vizsgálói döntés.
5. **A nyers adat érintetlen.** A rekonstrukció új `messages` sorokat hoz létre saját `job_id`-vel; az observations, az `ocr_attempts` és a `region_ocr` append-only. Ismételt futás azonos bemenettel újrahasznosít, nem duplikál.
6. **Nincs AI.** Az algoritmus determinisztikus; a felismert szöveget semmi nem egészíti ki.

## 2. Bemenet

Képkockánként egy fentről lefelé rendezett elemsor (`FrameView`):

| Elem (`Item`) | Forrás |
| --- | --- |
| Üzenetbuborék (`kind = message`) | M3 observation: befoglaló, irány, csonkoltság (fent/lent), idézet- és csatolmány-alrégió. M4 kiválasztott OCR: törzssorok, feladócímke, lábléc → idő (`HH:MM`). |
| Dátumelválasztó (`kind = date`) | M3 `date_separator` régió; szövege az OCR-lépésben (PSM 7) a `region_ocr` táblába kerül. |

A nem támogatott (`unsupported`) layoutú képkocka nem ad elemet; az utána következő képkocka új szegmenst nyit (ok: `layout_unsupported`). Ha két kiválasztott képkocka között M2-hiány van, szintén új szegmens indul (ok: `gap_<M2 ok>`).

## 3. Illesztés (align)

A szegmens globális sora entitások (`Entity`) listája. Az új képkocka (B) elemsorát az előző feldolgozott képkocka (A) szeletéhez illesztjük. A jelöltek **eltolások**: B első eleme A melyik eleméhez (vagy az előtte/utána levő új helyhez) kerül.

Egy eltolás akkor **érvényes**, ha:

1. **Tartalmi összeférhetőség** (`compatibility`) minden átfedő párnál. Kemény ellentmondás, amely kizárja a párosítást:
   - eltérő irány (ha egyik sem `unknown`);
   - eltérő idő (ha mindkettő ismert);
   - eltérő feladócímke;
   - idézet vagy csatolmány az egyiken van, a másikon nincs (teljes nézetek közt);
   - teljes nézetek közt a magasság eltérése több mint `height_tolerance_dp` (4 dp).

   Ha nincs ellentmondás, a pontszám a szöveg-hasonlóság. Csonkolt elemnél a rövidebb sor tartalmazását mérjük (`partial_containment`, 0,75). Szöveg nélküli darab gyenge pontot kap (0,1), így önmagában nem dönt.

   **Az M8 benchmark alapján pontosítva (`RECON_VERSION = 2`):**
   - **Entitás minden nézetével** (`entity_compatibility`).
     - A kemény ellentmondást (irány, idő, feladó) az entitás *összes* eddigi nézetével vizsgáljuk.
     - A tartalmi pontszám a legjobban egyező nézeté. Így egy hibás csonkolt nézet nem teheti érvénytelenné a helyes illesztést. Ilyen hibás nézet például a levágott idézet, amelyet a felismerés törzsszövegként olvasott; ez korábban téves összevonást okozott.
   - **Fordított tartalmazás:** ha a másik nézet teljes, egyezésnek számít az is, ha a teljes nézet minden sora megvan a darabban. A darab többletsorai a layout fel nem ismert alrégiói lehetnek (idézet, feladócímke); ezek korábban szegmenstörést okoztak.
2. **Egységes Δy.** Az A-ban is látott párok függőleges elmozdulása egyetlen görgetéssel magyarázható (eltérés legfeljebb `shift_tolerance_dp`, 6 dp).
3. **Nincs láthatósági ellentmondás** (`_visibility_ok`). B egy új, párosítatlan eleme A koordinátáiba vetítve nem eshet teljesen A nézetablakába, mert akkor A-n is látnunk kellett volna. Ugyanez fordítva is érvényes. Ez dönti el az ismétlődő, azonos üzenetek esetét. A **dátumelválasztók kimaradnak** ebből a próbából: a dátumfelismerés a leggyengébb láncszem, és egy elmaradt vagy hamis dátum miatt nem bontjuk szét a beszélgetést (M8).

A legjobb pontszámú érvényes eltolás nyer. **Kétértelmű** az illesztés, ha:

- egy másik eltolás pontszáma `ambiguity_margin`-en (0,5) belül van, és más hozzárendelést adna; vagy
- van egy másik érvényes eltolás, amely szintén erős, és valódi görgetést feltételez.

Ha nincs érvényes eltolás, a folytonosság nem igazolható: új szegmens nyílik (ok: `alignment_failed`).

## 4. Részleges üzenetek

A nézetablaknál magasabb, vagy csak a szélén látott üzenet több darabban érkezik. A darabok az illesztés révén egy entitásba kerülnek. A szöveget `merged_lines()` állítja össze:

- Ha van teljes nézet, az a szöveg forrása (`primary`).
- Ha csak darabok vannak, a sorokat **átfedés szerint** fűzzük össze (`_stitch`). Ha két darab között nincs közös sor, a hézagot `[…]` jelöli, és az üzenet `partial_merge_unverified` jelzést kap.
- A csak darabokban látott üzenet `is_partial = 1` és `partial_only` jelzésű.

## 5. Tárolás

| Tábla | Tartalom |
| --- | --- |
| `conversations` | Szegmensenként egy sor (`segment_index`, `layout_profile`, `job_id`). |
| `messages` | `order_index` (a felület sorrendje), irány, feladó, `text_candidate`, `is_partial`, időbélyeg (nyers / normalizált / állapot), `attachment_note`, `review_status`, `reconstruction_flags_json`. |
| `message_sources` | Az üzenet összes observationje szereppel (`primary` / `partial` / `repeat_view`). |
| `gaps` | `segment_break` a szegmenshatárokon (kezdő és záró videópozícióval, az ok az `uncertainty` mezőben). |
| `messages_fts`, `messages_fts_folded` | Teljes szövegű keresés ékezethűen és ékezet nélkül. |

**Időbélyeg.** A nyers érték a dátumelválasztó szövege és a lábléc ideje. Normalizált érték (`YYYY-MM-DDTHH:MM`) csak teljes dátumból (pl. „2026. 11. 28.”) készül, **időzóna nélkül**. Relatív dátumnál (például „Ma”, „Nov 21”) csak a nyers érték marad, `observed` állapottal. Ha az idő visszafelé ugrik egy napon belül, az üzenet `time_order_conflict` jelzést kap. A sorrend ilyenkor is a felületé marad, nem rendezzük át.

**Review-jelzések** (bármelyik → `review_status = needs_review`):

| Jelzés | Jelentés |
| --- | --- |
| `ambiguous_alignment` | Több eltolás is érvényes; a sorrend vagy az összevonás nem biztos. |
| `partial_only` | Csak csonkolt darabokban látott üzenet. |
| `partial_merge_unverified` | A darabok átfedés nélkül fűződtek össze (`[…]`). |
| `direction_unknown` | Az irány nem állapítható meg. |
| `time_order_conflict` | Az idő ellentmond a felület sorrendjének. |
| `empty`, `low_confidence`, `uncertain_words`, `pictographs`, `engine_error` | A kiválasztott OCR-kísérlet jelzései (M4). |

## 6. Példák

### 6.1. „A B C / B C D”

```
A képkocka:  A  B  C
B képkocka:     B  C  D      (görgetés lefelé)
Eredmény:    A  B  C  D      B és C két forrással (primary + repeat_view)
```

### 6.2. Két azonos „OK”

```
Képkocka 1:  X  OK₁  OK₂  Y
Képkocka 2:      OK₁  OK₂  Y  Z
```

Szöveg szerint az „OK₂ ↔ OK₁” párosítás is lehetséges (eltolás +1). Ez azonban a Δy-próbán elbukik, mert X és Y elmozdulása eltér. Ha mégsem bukna el, a láthatósági próbán bukik: OK₂-nek a képkocka 1 nézetablakában is látszania kellett volna. Eredmény: két külön üzenet.

### 6.3. Periodikus, kétértelmű eset

Nyolc azonos „OK” egyenlő közökkel, és a második képkocka pontosan egy periódussal lejjebb van. Az eltolás 0 (nincs görgetés) és +1 (egy periódus) egyaránt minden feltételt teljesít. Az algoritmus nem dönt csendben: `ambiguous_alignment` → review.

### 6.4. Dátumváltás

A dátumelválasztó entitás a helyén marad. Az utána következő üzenetek időbélyeg-kontextusa a szövege lesz:

```
„2026. 11. 28.”  Üzenet 0 … 10:02   → 2026-11-28T10:02
„2026. 11. 29.”  Üzenet 6 … 09:15   → 2026-11-29T09:15
```

### 6.5. Chatváltás (vágás)

A második chat elemsorával egyetlen eltolás sem érvényes (irány, idő és szöveg ellentmond), ezért új szegmens nyílik, `segment_break` gappel. A két chat üzenetei nem keverednek.

## 7. Határesetek és korlátok

- **Csak az előző képkockához illesztünk.** Ha két kiválasztott képkocka között nincs közös elem (túl gyors görgetés), új szegmens indul. Ez lehet ugyanannak a chatnek a folytatása is; az összekapcsolás vizsgálói döntés (M6–M7 review).
- **Ismétlődő tartalom túl nagy görgetéssel.** Ha a periodikus minta teljes nézetablaknyi, a geometria sem dönt; ilyenkor `ambiguous_alignment` jelzés kerül rá.
- **Szerkesztett vagy törölt üzenet** a felvétel közben: a magasság- vagy szövegeltérés miatt két külön üzenetként jelenhet meg. Nincs csendes összevonás; review.
- **OCR-hiba a lábléc idején.** Ha az idő hibásan olvasott, a kemény időfeltétel összevonást akadályozhat meg. Ez duplikációt okozhat, de hamis összevonást nem (biztonságos irány).
- **Relatív dátum** („Ma”, „Tegnap”) nem normalizálódik, mert a felvétel dátuma nem bizonyított tény.
- **Az idő sorrendje nem rendezi az üzeneteket**: a felület sorrendje a bizonyíték; az ellentmondás csak jelzés.
- **Review műveleti API:** a kézi javítás, az összevonás, a szétválasztás és a szegmens-összekapcsolás műveletei az M6-ban készülnek (plan.md 15. szakasz: M5–M6). Az M5 az ehhez szükséges jelzéseket és forráskapcsolatokat állítja elő.

**Idő a láblécből:** a felül csonkolt buborék láblécének idejét nem használjuk, ha a lábléc a nézetablak felső széléhez ér. Ilyenkor maga a lábléc is csonka; egy 47 px-es szeleten az OCR „1:59”-et olvasott „9:35” helyett, ami hamis időellentmondás miatt téves illesztést okozott (M8). **Idő a láblécből:** az óra előtt nem állhat számjegy, a perc után igen. Az OCR a kézbesítési pipát gyakran szóköz nélkül olvassa az időhöz („9:21W”, „9:144” → 9:21, 9:14). Dátumból vagy más számból nem képez időt.

## 8. Konfiguráció (`ReconConfig`)

| Paraméter | Alapérték | Szerep |
| --- | --- | --- |
| `text_match` | 0,85 | Teljes nézetek szöveg-hasonlóságának küszöbe. |
| `partial_containment` | 0,75 | Csonkolt darab sorainak tartalmazási küszöbe. |
| `height_tolerance_dp` | 4 | Teljes nézetek megengedett magasságeltérése. |
| `shift_tolerance_dp` | 6 | A párok Δy-eltérésének tűrése. |
| `ambiguity_margin` | 0,5 | Ennél közelebbi alternatív eltolás → kétértelmű. |

A konfiguráció és az algoritmus verziója (`RECON_VERSION`) bekerül az idempotencia-kulcsba és az auditba.

## 9. Mérés (arany minta)

`tests/integration/test_m5_reconstruction.py`: a teljes lánc mock nélkül fut (ffmpeg → M2 → M3 → M4 Tesseract → M5) egy 1080×2400-as, magyar ékezetes, szintetikus Signal-szerű felvételen. A felvétel tartalma:

- két nap, dátumváltással;
- két egymás utáni, azonos „OK” üzenet;
- legörgetés 1500 px-ig, majd visszagörgetés 400 px-ig;
- vágás egy sötét témájú, másik chatre.

Eredmény:

- 2 szegmens, keveredés nélkül;
- pontosan két „OK”;
- az arany sor rendezett, duplikáció nélküli, összefüggő részlete;
- minden observation pontosan egy forrás;
- a második nap üzenetei 2026-11-29 dátumot kapnak;
- ékezet nélküli FTS-találat;
- az ismételt futás újrahasznosít.

Egységtesztek (`tests/unit/test_reconstruction_align.py`, 12 eset): A B C / B C D, források megőrzése, két és három azonos „OK”, visszagörgetés, dátumváltás, chatváltás, azonos szöveg eltérő idővel, csak darabokban látott hosszú üzenet, átfedés nélküli fűzés, periodikus kétértelműség, egyértelmű eset jelzés nélkül.

**Korlát:** a mérés szintetikus felvételen készült. A valódi Signal-felvételen mért pontosság az M8 benchmark feladata.

## Mért görgetés (`RECON_VERSION = 5`, valós Signal-felvétel alapján)

**Miért:** valós felvételen a layout nem minden képkockán ugyanazokat a dobozokat találta meg (kimaradó fotó, lebegő dátumcímke, buborék nélküli emoji), ezért a dobozok egyezésére épülő illesztés a szomszédos képkockák nagy részén elbukott.

**Mérés (`reconstruction/scroll.py`):** a nézetablak mintasávjai adják a jelölt eltolásokat; minden jelöltet az élpontok egyezése pontoz. Nincs eredmény, ha a legjobb gyenge (< 0,6), vagy egy másik eltolás 0,2-en belül van (ismétlődő tartalom).

**Elhelyezés (`align.place`):** egyértelmű mérésnél minden elem a szegmens tartalmi koordinátájába vetül, és az azonos helyen álló elem ugyanaz az üzenet. Irány-, idő-, feladó- vagy szövegellentmondásnál a mérést elvetjük (csatolmánynál a szöveg nem ellenérv), és a korábbi tartalmi illesztés fut.

**Korlátok:**
- a küszöbök egyetlen valós felvétel 90 másodperces részletén és szintetikus adaton ellenőrzöttek;
- a nem támogatott layoutú képkocka továbbra is szegmenshatár;
- ha a layout két fotót egy dobozba von, azt az illesztés nem választja szét.

**`RECON_VERSION = 6`:** tartalmi illesztés után a csak csonkán ismert elem helyét a teljes nézet felülírja. Enélkül egy később, a másik végén levágva látott darab új üzenetként jelent meg (benchmark, 19. videó).
