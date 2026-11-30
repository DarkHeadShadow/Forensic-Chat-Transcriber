# Kézi javítás (review) – M6

Ez a dokumentum a felismerési hibák AI nélküli, forenzikailag nyomon követhető javítását írja le. Követelmények: plan.md 15. szakasz (kötelező MVP). A grafikus felület az M7-ben készül, és ugyanezt az API-t hívja.

Kód: `src/engine/fct_engine/review/` (`service.py` – műveletek, `working_set.py` – munkaváltozat és FTS, `carryover.py` – javítások átvitele, `search.py` – keresés).

## 1. Alapelvek

- **A nyers adat érintetlen.** A javítás nem írja át az observationt, az OCR-kísérletet, a kivágást vagy a nyers OCR-szöveget (`text_candidate`). A javított szöveg a `text_verified` mezőbe kerül.
- **Semmi nem törlődik.** A téves felismerés kizárást kap. Az összevont üzenet `excluded` státuszt és hivatkozást kap. A forráskapcsolat adatbázis-szinten sem törölhető (trigger).
- **Minden lépés napló.** Minden módosítás review eseményt hoz létre (append-only), a következő adatokkal: eseménytípus, mező, előző és új érték, indok, vizsgáló, UTC, forrás-observation és -képkocka, előző és új revízió. Mellé audit esemény is kerül a hash-láncba, de chat tartalom nélkül.
- **Egy tranzakció.** A megjelenített állapot, a review esemény, az FTS index és az audit együtt rögzül, vagy egyik sem. Megszakításnál (Ctrl+C, hiba) visszagörgetés történik.
- **Optimistic concurrency.** Minden módosító művelet megkapja a vizsgáló által látott revíziót (`expected_revision`). Ha az elavult, `stale_revision` hiba következik (3-as kód), és semmi nem változik: más vizsgáló javítása nem íródik felül.
- **Indok kötelező** minden módosításnál, a jóváhagyás kivételével.

## 2. Munkaváltozat

Bizonyítékonként az `active_reconstruction` tábla jelöli, melyik rekonstrukció a munkaváltozat. A review, a keresés és az export ezen dolgozik. A korábbi rekonstrukciók üzenetei megmaradnak, de nem módosíthatók (`message_not_current`).

## 3. Státuszok

| Státusz | Jelentés | Hogyan jön létre |
| --- | --- | --- |
| `unreviewed` | Nem ellenőrzött, jelzés nélkül. | Rekonstrukció |
| `needs_review` | Ellenőrizendő: rekonstrukciós vagy OCR-jelzés, illetve **mentett, de még nem jóváhagyott javítás**. | Rekonstrukció; `update`, `merge`, `split`, `add` |
| `verified` | Jóváhagyva, változtatás nélkül. | `approve` |
| `corrected` | Jóváhagyva, javítással. | `approve` (javított üzeneten) |
| `unreadable` | A vizsgáló szerint olvashatatlan. | `update --field status --value unreadable` |
| `excluded` | Kizárva (téves felismerés vagy összevonással beolvasztva). | `exclude`, `merge` |

A mentés és a jóváhagyás külön művelet: mentett, de nem jóváhagyott javítás soha nem `verified`. Az arculati paletta szerint a `verified` és a `corrected` zöld („ellenőrzött”), a `needs_review` és az `unreviewed` sárga, a többi piros. Minden felületen szöveges címke is jelöli a státuszt.

## 4. Műveletek

A CLI és az M7 IPC ugyanazokat a műveleteket hívja. Minden parancs elfogad `--json` kapcsolót és `--examiner` vizsgálóazonosítót.

| Művelet | CLI | Lényeg |
| --- | --- | --- |
| Lista | `review list [--status S] [--evidence-id E]` | A munkaváltozat üzenetei revízióval, jelzésekkel és szöveggel. |
| Javítás | `review update --message-id M --field F (--value V \| --value-file P \| --unknown) --expected-revision N --reason R [--source-observation-id O]` | Mezők: `text`, `sender_label`, `direction`, `timestamp_raw`, `timestamp_normalized`, `timestamp_status`, `is_partial`, `attachment_note`, `status`. Részletek a táblázat alatt. |
| Jóváhagyás | `review approve --message-id M --expected-revision N` | Az eredmény `verified` vagy `corrected`. Kizárt vagy olvashatatlan üzenet nem hagyható jóvá. |
| Kizárás | `review exclude …` | Az üzenet és a forrásai megmaradnak. |
| Visszavonás | `review revert … (--event-id E \| --to-original)` | Részletek a táblázat alatt. |
| Összevonás | `review merge --message-id A --message-id B --expected-revision a --expected-revision b --reason R [--text T]` | Részletek a táblázat alatt. |
| Szétválasztás | `review split --message-id M --part T1 --part T2 [--part-sources o1,o2] …` | Részletek a táblázat alatt. |
| Átsorolás | `review reorder --message-id M (--after-message-id X \| --to-start) …` | Részletek a táblázat alatt. |
| Kézi felvétel | `review add --conversation-id C --text T (--observation-id O \| --frame-id F --bbox x,y,w,h) [--after-message-id X] [--direction D] [--sender-label L] [--timestamp-raw T] --reason R` | Részletek a táblázat alatt. |
| Előzmény | `review history --message-id M` | Az üzenet minden eseménye, időrendben. |
| Keresés | `search --query Q [--folded] [--prefix] [--status S] [--include-excluded]` | FTS5, ékezethűen vagy ékezet nélkül; lásd az 5. pontot. |

**Javítás (`update`).**
- A többsoros szöveget fájlból érdemes megadni (`--value-file`, UTF-8).
- A nem igazolható adat `--unknown` kapcsolóval ismeretlennek jelölhető.
- A normalizált idő csak forrás-observationnel javítható, és időzónát nem tartalmazhat.
- Az eredmény mindig `needs_review` státusz; ez alól csak a `status` mező kivétel.

**Visszavonás (`revert`).**
- Egy adott esemény visszavonható: `update`, `approve`, `exclude`, `revert` vagy `merge`.
- Visszavonás után az érintett mezők az esemény előtti értéket kapják vissza.
- Ha valamelyik mező az esemény óta ismét változott, a visszavonás `revert_conflict` hibával leáll, mert felülírná a későbbi javítást.
- A `--to-original` minden mezőt a rekonstrukció eredményére állít vissza.
- Mindkét esetben új esemény keletkezik; a korábbi események megmaradnak.

**Összevonás (`merge`).**
- Csak egy szegmensen belüli, egymás melletti két üzenet vonható össze; a kizártakat ilyenkor nem számítjuk.
- A korábbi üzenet marad meg; a másik `excluded` státuszt kap, és a túlélőre hivatkozik.
- A beolvasztott üzenet forrásai a túlélőhöz tartoznak.
- `--text` nélkül a túlélő szövege marad (duplikátum esete); szétesett üzenetnél a vizsgáló adja meg az egyesített szöveget.
- `revert`-tel visszavonható.

**Szétválasztás (`split`).**
- Az eredeti üzenet az első rész lesz.
- A további részek új, `manual` eredetű üzenetek, közvetlenül az eredeti után.
- A részek forrása csak az eredeti üzenet (vagy az általa beolvasztott üzenet) forrása lehet.

**Átsorolás (`reorder`).**
- A szegmens többi üzenetének indexe újraszámozódik, de a revíziójuk nem nő, mert a tartalmuk nem változott.

**Kézi felvétel (`add`).**
- Forrás nélkül nem lehetséges.
- Meglévő observation is megadható forrásként, vagy egy képkocka és egy téglalap.
- Az utóbbiból a hash-ellenőrzött képkockából új kivágás és `manual` observation készül.

### Inverz műveletek

| Téves művelet | Helyreállítás |
| --- | --- |
| javítás, jóváhagyás, kizárás | `revert --event-id` vagy `revert --to-original` |
| összevonás | `revert --event-id <merge esemény>` (mindkét üzenet visszaáll), vagy `split` |
| szétválasztás | a rész kizárása, vagy összevonás |
| kézi felvétel | `exclude` |
| átsorolás | újabb `reorder` |

### Példa

```powershell
python -m fct_engine review list --case-dir D:\FCT-Cases\Demo --status needs_review
python -m fct_engine review update --case-dir D:\FCT-Cases\Demo --message-id <M> --field text `
    --value "Holnap találkozunk?" --expected-revision 1 --reason "ékezet a kivágás alapján"
python -m fct_engine review approve --case-dir D:\FCT-Cases\Demo --message-id <M> --expected-revision 2
python -m fct_engine search --case-dir D:\FCT-Cases\Demo --query talalkozunk --folded
```

## 5. Keresés (FTS5)

Két index van: egy ékezethű (`őr` ≠ `or`) és egy ékezetfüggetlen (`remove_diacritics 2`). Az index soronként jelöli a szöveg forrását:

| Forrás | Tartalom |
| --- | --- |
| `ocr` | A nyers OCR-szöveg. |
| `approved` | Jóváhagyott üzenet szövege. |
| `pending` | Mentett, de még nem jóváhagyott javítás; külön sorként, hogy a vizsgáló a saját javítására is kereshessen. |

A felhasználó keresőszövegéből idézőjeles kifejezések lesznek, így FTS5-operátor (`OR`, `NEAR`, `*`, oszlopszűrő) nem injektálható. A szavak között ÉS kapcsolat van.

## 6. Új rekonstrukció és a kézi javítások

Új OCR-futás (például más motorral vagy nyelvvel) új rekonstrukciót hoz létre. Ez ugyanabban a tranzakcióban **átveszi** a korábbi munkaváltozat döntéseit, majd aktívvá válik (`carryover.py`).

A párosítás a rekonstrukcióból származó forrás-observationök kölcsönösen legnagyobb átfedése szerint történik. Szöveg alapján nem párosítunk.

| Régi döntés | Az új munkaváltozatban |
| --- | --- |
| Javított mező | A vizsgáló értéke átkerül. Ha az új nyers érték eltér attól, amit annak idején javítottak: `review_conflict` jelzés és `needs_review`. |
| Jóváhagyás, olvashatatlan, kizárás | Átkerül; ha az OCR-szöveg megváltozott, ütközésként `needs_review` lesz. |
| Összevonás, szétválasztás, átsorolás | Nem játszható vissza automatikusan: `review_structural_conflict` jelzés. |
| Kézi és szétválasztott üzenet | Másolat a régi szomszédja megfelelője mellé, `carried_manual` jelzéssel, `needs_review` státusszal. |
| Nem elhelyezhető | Az auditban az `unplaced` listán szerepel. A régi rekonstrukció érintetlen, így semmi nem vész el. |

Az átvitel minden új üzeneten review eseményt hagy, amely a régi üzenetre hivatkozik (`carried_from_message_id`). A `process` kimenete összesíti az eredményt.

Ha a `process` egy korábbi beállítással fut újra, a régi feladatot újrahasznosítja, de nem állítja vissza munkaváltozatnak. A kimenet `active` mezője ezt jelzi.

## 7. Korlátok

- A szegmensek összekapcsolása (ugyanaz a chat egy vágás után) még nem review-művelet; a plan.md 15. szakaszának listája nem tartalmazza.
- A kötegelt javítás (előnézettel, kijelölt rekordokon) és a mentetlen módosítás figyelmeztetése felületi funkció: M7.
- A vizsgálói megjegyzés (forrás nélküli annotáció) nem üzenet; külön annotációs funkcióként később készülhet.
