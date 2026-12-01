# `viber-android` profil (M9)

Viber Android chatfelvételekhez (álló kép, világos és sötét téma, egyszínű háttér). A JSON nem enged kommentet, ezért a mezők leírása itt található (plan.md 13. szakasz).

> **Kalibráció:** a küszöbök **szintetikus, nyilvános képernyőképek alapján közelített felületen** kalibráltak (`tests/synthetic_messengers.py`). Valódi Viber-felvételen mért pontosság nincs; valódi mintán újra kell hangolni őket.

Az adapter a Signal-adapter geometriai módszerét használja ([../signal/README.md](../signal/README.md) – ott minden közös kulcs leírása megtalálható). Az algoritmus és a mérések: [docs/LAYOUT.md](../../docs/LAYOUT.md).

## `selection`

A `signal-android` profillal azonos (egyszínű háttér, nincs szükség háttérkisimításra).

## `layout` – a Signal-értékektől eltérő kulcsok

| Kulcs | Érték | Jelentés |
| --- | --- | --- |
| `bg_delta` | 9 | Világos témában a bejövő buborék kontrasztja kicsi (≈ 19 egység a fehér háttértől). |
| `footer_outside` | true | Az idő (kimenőnél a kézbesítési jelzéssel) a buborékon **kívül**, a túloldali szabad sávban, a buborék aljához igazítva áll. A keresési sáv `footer_outside_max_dp` (80) széles és `footer_outside_h_dp` (24) magas; a buborékhoz legközelebbi szövegcsoport a lábléc, ha legfeljebb `footer_outside_gap_dp` (16) távolságra kezdődik (a buborék 2 dp-es környezete kimarad). A nézetablak szélén levágott idő nem lábléc. |
| (következmény) | – | A forráskapcsolat miatt az observation befoglalója (és így a kivágott forráskép) a buborékot **és** a mellette álló időt együtt tartalmazza. A buborékon belül nincs lábléc-keresés (a jobbra zárt utolsó szó különben „láblécnek” látszana). |
| `date_pill` | true | A dátumelválasztó kitöltött pirula (lásd a WhatsApp-profilt). |
| `date_max_h_dp` | 40 | A pirula magasabb a csupasz dátumszövegnél. |
| `reaction_max_h_dp`, `reaction_max_w_dp` | 0, 0 | Reakció nincs modellezve; a „reakció méretű” kizárás az egysoros rövid buborékot is elvetné (M9 mérés), ezért ki van kapcsolva. |
| `min_bubble_w_dp` | 24 | A lábléc kívül áll, így a rövid szövegű buborék keskeny lehet („Ja” 0,85-ös betűvel ≈ 31 dp). |

## `ocr`

A `signal-android` profillal azonos.

## Korlátok

- Nincs modellezve: reakció (a Viber jelölése valódi minta nélkül nem kalibrálható), egyedi háttérkép, matrica, hangüzenet, közösségi (Community) nézet.
- Felül csonkolt buboréknál a feladócímke nem jelölt (konzervatív, mint Signalban).
- Szintetikus mérés (M9, független `e2e-viber-v3`): üzenet-recall 98,0% (95% CI 96,1–99,0%), téves összevonás 0. Valódi Viber-felvételen nem validált (docs/BENCHMARK.md 9. szakasz).
