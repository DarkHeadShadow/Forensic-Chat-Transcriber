# Alpha release gate – 2026-12-31

**Kritikus kapu: TELJESÜL** (minden kritikus teszt sikeres; kihagyás csak az indokolt engedélylista szerint).

| Csoport | Eredmény | Összegzés |
| --- | --- | --- |
| integritás (bizonyíték, hash, audit lánc, migráció, verify) | ✔ | 72 passed, 1 skipped, 15 subtests passed in 1.39s |
| provenance (forráshivatkozás, kivágás-hash, export-manifest) | ✔ | 16 passed in 21.20s |
| offline (nincs hálózati modul, teljes lánc tiltott hálózattal) | ✔ | 3 passed in 5.13s |
| XSS / CSV injection | ✔ | 2 passed in 0.37s |
| ismétlődő üzenetek (azonos „OK”, visszagörgetés) | ✔ | 17 passed in 26.51s |
| kézi javítás (plan.md 15. elfogadási tesztek) | ✔ | 17 passed in 1.43s |
| desktop: IPC, felület, UI Automation smoke (forrásra ugrás, javítás, export, újranyitás) | ✔ | Összesen: 24 · sikeres: 24 · hibás: 0 · kihagyva: 0 |

Engedélyezett, indokolt kihagyások (minden más kihagyás bukás):

- `SKIPPED [1] tests\unit\test_ingest.py:191: Szimbolikus link létrehozása nem engedélyezett ezen a gépen` – Windows alatt symlink csak fejlesztői móddal / jogosultsággal hozható létre (rendszergazdai parancs tilos). Ugyanazt a védelmet a test_junction_parent_rejected (junction) lefedi.

## Célértékek (benchmark)

Forrás: `benchmark\reports\e2e-2026-12-31.json` (szintetikus felület – felső becslés).

| Mérőszám | Érték | Cél | Teljesül |
| --- | --- | --- | --- |
| CER (teljesen látott, nyers) | 0.12% (20/16550) | < 0.02 | ✔ |
| Üzenet-recall (kiválasztott képkockák) | 100.00% (414/414) | > 0.98 | ✔ |
| Irány | 100.00% (414/414) | > 0.99 | ✔ |
| Téves összevonás | 0.00% (0/414) | < 0.001 | ✔ |
| Sorrend | 100.00% (384/384) | > 0.99 | ✔ |
| Forráslefedettség | 100.00% (419/419) | >= 1.0 | ✔ |

Elmaradt célok (alpha korlátozásként jelölve): nincs.

A gate a szintetikus Signal-szerű felületen mér; valódi felvételen mért pontosság nem állítható (docs/RELEASE.md).
