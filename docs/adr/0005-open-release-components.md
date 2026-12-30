# ADR 0005 – Szabad (nyílt) kiadás: Apache-2.0 és külön telepített FFmpeg/PyAV

- **Állapot:** Elfogadva (a felhasználó 2026-12-01-én a „B” utat választotta); a lenyomatok rögzítve, a telepítő forgatókönyve megírva, de nincs lefordítva
- **Dátum:** 2026-12-01
- **Forrás:** docs/DEPENDENCIES.md, docs/RELEASE.md (FFmpeg/PyAV licenckérdés); felhasználói döntés

## Kontextus

A felhasználó szabadon használhatóvá akarja tenni az FCT-t. A mostani alpha csomag a PyAV kerékcsomagját is tartalmazza (`site/av.libs/`), benne a `libx264` és `libx265` DLL-ekkel (GPL-es kódolók). A PyAV saját bevallása szerint az FFmpeg-je LGPL, de a build-konfiguráció GPL-es könyvtárakat is említ, ezért a csomag terjesztése GPL-kötelezettségeket vonhat maga után. Az FCT csak dekódol, kódolót nem használ.

## Döntés

1. **Az FCT licence Apache-2.0** (`LICENSE`, `NOTICE`; jogtulajdonos: DarkHeadShadow, a felhasználó 2026-12-01-i közlése szerint).
2. **A PyAV és az FFmpeg nem része az FCT csomagnak.**
   - A csomagépítő alapból kihagyja a PyAV-ot (2026-12-31 óta `--with-pyav` kapcsolóval beépíthető, lásd a „Módosítás” szakaszt).
   - Az FCT PyAV nélkül is betölt; a videófeldolgozás `pyav_missing` hibát ad, a review, keresés, export és ellenőrzés működik.
3. **A telepítő opcionálisan felajánlhatja a letöltést** (Inno Setup, külön jóváhagyással):
   - csak a felhasználó kifejezett kérésére;
   - rögzített verzió és forrás, a `components.json` szerinti SHA-256 ellenőrzéssel; eltérés vagy üres lenyomat esetén nincs telepítés;
   - offline út: a felhasználó saját komponenst és útvonalat adhat meg (docs/COMPONENTS.md).
4. A futásidőre továbbra is érvényes: nincs külső adatforgalom (ADR 0003). A letöltés telepítési idejű és kérésre történik.

## Következmények

- (+) Az FCT csomag GPL-mentes, így az Apache-2.0 érvényes; a jogi kockázat a komponens telepítőjére és forrására kerül át.
- (−) Új telepítési lépés; a PyAV nélküli csomag önmagában nem dolgoz fel videót.
- (−) Nyitott: a lenyomatok rögzítése (letöltés és hash-számítás jóváhagyással), a telepítő elkészítése, a jogtulajdonos-név és az arculat közzétételének jóváhagyása, a névellenőrzés.
- Ez az ADR nem jogi vélemény; kiadás előtt licencjogász ellenőrzése javasolt.

## Módosítás (2026-12-31, a felhasználó döntése)

A kiadott bináris csomag tartalmazhatja a PyAV-ot (`build_alpha.py --with-pyav`). Ilyenkor a csomag egésze GPL-3.0 szerint terjeszthető: mellékeli a GPL-3.0 szövegét és a megjegyzést (`licenses/`), a Release pedig a harmadik féltől származó GPL/LGPL könyvtárak megfelelő forrását. Az FCT saját forrása Apache-2.0 marad.
