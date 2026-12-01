# Arculati integráció

Forrás: [FCT-arculati-integracio.md](../FCT-arculati-integracio.md) (a plan.md követelményei az irányadók).

## Jogi státusz (2026-12-01)

- **Eredet:** a logót és az ikonokat az FCT szerzői maguk készítették, AI-val (ChatGPT) generálták. Külső megrendelő vagy harmadik fél jogosult nincs.
- **Licenc:** az Apache-2.0 (`LICENSE`) a forráskódra vonatkozik, az arculatra nem. Az arculat az FCT azonosítására használható; módosított vagy továbbfejlesztett változatok (forkok) más logót használjanak, hogy ne téveszthessék meg a felhasználókat.
- **Szerzői jogi bizonytalanság:** kizárólag AI-val generált kép szerzői jogi védelme országonként eltér (az USA-ban és Magyarországon emberi alkotót kíván), ezért másolás elleni oltalom nem biztos. A megkülönböztető használat védelme védjegybejegyzéssel lehetséges, ez nem szerzői jogi kérdés.
- **Hasonlóság:** AI-generált logó véletlenül emlékeztethet meglévőre. Kiadás előtt fordított képkeresés (pl. Google Lens, TinEye) javasolt, az eredményt ide kell rögzíteni.
- Ez nem jogi vélemény.

| Fordított képkeresés | Dátum | Eredmény | Végezte |
| --- | --- | --- | --- |
| Google Lens | 2026-12-01 | Azonos találat nincs (a felhasználó közlése) | a felhasználó |
| TinEye | 2026-12-01 | Azonos találat nincs (a felhasználó közlése) | a felhasználó |

## M0 állapot (2026-11-29)

A grafikus felület (WPF) és a riportgenerálás még nem létezik, ezért a követelmény 12. pontja szerint a tényleges integráció **későbbi feladatként** van rögzítve. M0-ban elvégezve:

- A jóváhagyott csomag (`FCT-arculati-csomag.zip`, integritásellenőrzés hibátlan) **változatlanul** kibontva az [assets/](../assets/) mappába.
- Az eredeti fájlok SHA-256 jegyzéke: [assets/SHA256SUMS](../assets/SHA256SUMS). A `tests/unit/test_assets_integrity.py` minden tesztfuttatáskor ellenőrzi, hogy egyetlen bájt sem változott (6. pont).
- A `.gitignore` az `assets/` tartalmát kifejezetten engedélyezi (a többi képfájl ügyadat lehet, ezért tiltott).

## Tartalom

| Fájl | Felhasználás |
| --- | --- |
| `assets/icons/FCT.ico` (16–256 px, több felbontás) | EXE ikon, címsor, tálca, asztali parancsikon, telepítő |
| `assets/icons/FCT-{16…1024}.png`, `FCT-master.png` | szükség szerinti raszteres ikonméretek |
| `assets/logos/FCT-logo.png`, `-600`, `-1200` | indítókép, főablak, Névjegy, HTML/PDF riport fejléc |

A csomag csak raszteres grafikát tartalmaz, SVG nincs. A 16/24 px ikon lekicsinyített, nem külön optimalizált piktogram.

## Színpaletta (jóváhagyott)

| Szerep | HEX | WPF erőforráskulcs (tervezett) |
| --- | --- | --- |
| Fő háttér | `#031426` | `Fct.Brush.Background` |
| Panelek | `#082B4D` | `Fct.Brush.Panel` |
| Aktív vezérlők | `#0078D4` | `Fct.Brush.Accent` |
| Kiemelések | `#00D9FF` | `Fct.Brush.Highlight` |
| Másodlagos elemek | `#B8E8FF` | `Fct.Brush.Secondary` |
| Szöveg | `#F2F7FC` | `Fct.Brush.Text` |
| Ellenőrzött üzenet (`verified`/`corrected`) | `#22C55E` | `Fct.Brush.Status.Verified` |
| Ellenőrizendő üzenet (`needs_review`/`unreviewed`) | `#F59E0B` | `Fct.Brush.Status.NeedsReview` |
| Hiba | `#EF4444` | `Fct.Brush.Status.Error` |

Megjegyzés: a plan.md 89. sora miatt a státusz **soha nem csak színnel** jelölt; mellé ikon/szöveg is kerül (akadálymentesség, színtévesztés).

## Későbbi feladatok (ütemezve)

| # | Feladat | Követelmény | Mérföldkő |
| --- | --- | --- | --- |
| B1 | `FCT.UI.csproj`: `<ApplicationIcon>` = `FCT.ico`; ikon és logó `Resource`-ként beágyazva (linkelve az `assets/` mappából, másolat nélkül) | 1, 7 | **Kész (M7)**; teszt ellenőrzi a linkelést és a SHA256SUMS egyezését |
| B2 | `Window.Icon` minden ablakon (címsor, tálca) | 2 | **Kész (M7)**: a közös `Fct.Window` stílusból |
| B3 | Indítókép (splash), főablak fejléc, Névjegy ablak logóval; `Stretch="Uniform"` az arányok megőrzésére | 3, 5 | **Kész (M7)**; a smoke teszt a fejléc-logót, a DPI-teszt a Névjegy logóját ellenőrzi |
| B4 | Sötét témában világos logópanel (a logó sötétkék felirata sötét háttéren nem olvasható) | 8 | **Kész (M7)**: `Fct.Brush.LogoPanel` |
| B5 | Színpaletta `ResourceDictionary`-ben, világos/sötét témával | paletta | **Kész (M7)**: `Themes/Dark.xaml`, `Themes/Light.xaml`; teszt: jóváhagyott színek, WCAG AA kontraszt |
| B6 | DPI-teszt: 100%, 125%, 150%, 200% (és per-monitor DPI), eredmények dokumentálva | 10, 11 | **Részben (M7)**: PerMonitorV2 manifest; renderteszt 4 nagyításon (arányos, a logó torzítatlan). A valódi Windows-méretezés és monitorváltás kézi ellenőrzése: M8. |
| B7 | HTML riport fejléc logóval – **beágyazott** (data URI vagy relatív, exporttal együtt másolt fájl), külső hivatkozás nélkül | 4, 7 | **Kész (M6)**: `FCT-logo-600.png` data URI-ként, beágyazás előtt az `assets/SHA256SUMS` szerint ellenőrizve; világos logópanel a sötét fejlécen; státuszszínek a palettából, szöveges címkével. Lásd docs/EXPORT.md 8. |
| B8 | PDF riport fejléc logóval | 4 | PDF export bevezetésekor (M9 után) |
| B9 | Inno Setup `SetupIconFile`, asztali parancsikon ikon | 2 | M8 (csak jóváhagyott csomagolásnál) |
