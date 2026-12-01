# `whatsapp-android` profil (M9)

WhatsApp Android chatfelvételekhez (álló kép, világos és sötét téma, alapértelmezett „doodle” tapéta). A JSON nem enged kommentet, ezért a mezők leírása itt található (plan.md 13. szakasz).

> **Kalibráció:** a küszöbök **szintetikus, nyilvános képernyőképek alapján közelített felületen** kalibráltak (`tests/synthetic_messengers.py`). Valódi WhatsApp-felvételen mért pontosság nincs; valódi mintán újra kell hangolni őket.

Az adapter a Signal-adapter geometriai módszerét használja ([../signal/README.md](../signal/README.md) – ott minden közös kulcs leírása megtalálható). Az algoritmus és a mérések: [docs/LAYOUT.md](../../docs/LAYOUT.md).

## `selection`

A `signal-android` profil értékei, egy kiegészítéssel:

| Kulcs | Érték | Miért |
| --- | --- | --- |
| `motion_flatten_delta` | 24 | A tapéta a képernyőhöz rögzített, nem görög. Ha kevés buborék látszik, a halvány minta a fázis-korrelációban „nulla eltolást” ad, és a görgetés észrevétlen marad (M9 mérés: hamis szegmenshatárok). A bélyegkép háttérközeli (±24 szürkeárnyalat) pixelei ezért kisimulnak a becslés előtt; a szöveg erős kontrasztja megmarad. |

## `layout` – a Signal-értékektől eltérő kulcsok

| Kulcs | Érték | Jelentés |
| --- | --- | --- |
| `wallpaper_open_dp` | 4 | A tapéta vékony vonalait ekkora nyitással távolítjuk el a „nem háttér” maszkból (a buborék, a pirula és a fejléc tömör felület, megmarad). A kép szélén a nyitás 0 értékű szegéllyel fut. |
| `detach_open_dp` | 30 | Egy tapétavonal hidat képezhet a buborék és a hozzá tapadó elem (reakció-pirula, „farok”) között. A nagy komponenseket a 30 dp-es nyitás magjához (+4 dp) vágjuk, így a pirula leválik; a kisebb elemek érintetlenek. |
| `header_solid` | true | A fejléc tömör, teljes szélességű sáv; határa az első sor, amelynek kevesebb mint `header_solid_frac` (0,9) része fejlécszínű. A fejléc a lyukkitöltés előtt kimarad a maszkból. |
| `footer_inline` | true | Az idő (és kimenőnél a pipák) az utolsó szövegsor végén áll, ha elfér; a törzssor befoglalója ilyenkor a lábléc előtti rész. |
| `date_pill` | true | A dátumelválasztó kitöltött pirula; a középre igazított, mindkét oldalon szabad, alacsony kitöltött felület nem buborék. |
| `date_max_h_dp` | 40 | A pirula magasabb a csupasz dátumszövegnél. |
| `edge_margin_max_dp`, `avatar_edge_margin_max_dp` | 24, 24 | Irány: mindkét oldalon kis margó (csoportban sincs avatar). |
| `footer_right_dp` | 20 | A lábléc a buborék jobb széléhez közel áll. |
| `reaction_delta` | 12 | Reakciókeresés küszöbe (a tapéta a maszkból már kiszűrve). |
| `reaction_shape_max_h_dp` | 27 | A buborékjelölt-szűrésnél a „reakció méretű” elem magassági határa. A pirula ≈ 24 dp, az egysoros rövid buborék 0,85-ös betűvel is ≈ 29 dp (M9 mérés: az „OK” buborék kimaradt). |
| `min_bubble_h_dp` | 26 | Az egysoros buborék alacsonyabb, mint Signalban (a lábléc nem külön sor). |
| `straight_edge_min` | 0,96 | A kisebb (8 dp) sarokkerekítés miatt a széles, teljes buborék szélső sora is ≈ 0,94 kiterjedésű; csonkoltnak csak a ténylegesen egyenes (vágott) él számít. |

## `ocr`

A `signal-android` profillal azonos. A törzsbe eső (soron belüli) lábléc területét az OCR a törzs kivágásán letakarja (`masked_regions` a `preprocessing_json`-ban), így az idő nem kerül a törzsszövegbe.

## Korlátok

- Fényképes vagy erősen mintás egyedi tapéta: `unsupported`.
- Nincs modellezve: rendszerüzenetek (titkosítási tájékoztató, „olvasatlan üzenetek” sáv), hangüzenet, matrica, szavazás, csoportos avatarok.
- Alul csonkolt buboréknál a lábléc nem jelölt (konzervatív, mint Signalban); felül csonkolt buboréknál a feladócímke nem jelölt.
- Szintetikus mérés (M9, független `e2e-whatsapp-v3`): üzenet-recall 96,3%, ez a 98%-os cél alatt van, téves összevonás 0. A hiba minden esetben szegmenstörés, üzenet nem vész el (docs/BENCHMARK.md 9. szakasz).
