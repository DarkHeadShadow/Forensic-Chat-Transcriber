# Képkocka-feldolgozás (M2): dekódolás, kiválasztás, hiányjelölés

Állapot: M2, 2026-11-29. Forrás: plan.md 6.1, 6.2, 6.6. Kód: `src/engine/fct_engine/video/` és `selection/`.

## 1. Áttekintés

```text
munkapéldány (read-only) ──► VideoDecoder ──► ContinuityMonitor ──► FrameSelector ──► PNG + rekord
  fájlobjektumon át,          PTS, time_base,    decode_error,          first_frame, scroll,
  protokoll nélkül            forgatás, VFR,     corrupt_frame,         scroll_settled, content_change,
                              is_corrupt         timestamp_jump,        scene_cut, discontinuity,
                                                 stream_ended_early     final_frame + tartalmi gapek
```

A futás egy `jobs` rekord (`kind = frames`). Az idempotencia-kulcs: bizonyíték + pipeline-azonosító + konfiguráció SHA-256. Kész feladatot nem futtatunk újra, a befejezetlen után csak `--resume` indít újat. A PNG-k egy `<job_id>.part` staging mappába kerülnek. A végén a munkapéldányt újra hash-eljük, és csak egyezés esetén történik meg az atomikus véglegesítés (mappa-átnevezés, majd egy tranzakcióban a képkockák, gapek és a feladatállapot).

## 2. Dekódolás (`video/decoder.py`)

- **Megnyitás fájlobjektumon át**: az FFmpeg nem kap útvonalat, így semmilyen protokollt (http, concat stb.) nem használhat.
- **PTS**: nyers egész és `time_base` tört; pozíció = `round(PTS × time_base × 10⁶)` pontos törtaritmetikával. Hiányzó PTS-nél a pozíció `None`, sorszám/FPS alapján nem számolunk.
- **Forgatás**: `np.rot90(kép, k = frame.rotation / 90)`. Az FFmpeg automatikus forgatásával pixelpontosan ellenőrizve (90°, −90°, 180°). 90 fok nem-többszörösét hibaként utasítjuk el.
- **Stream-választás**: a legnagyobb felbontású videóstream (`--stream-index` felülírja).

## 3. Folytonosság (`video/continuity.py`) – integritási gapek

| Gap | Mikor | Feladatállapot |
| --- | --- | --- |
| `decode_error` | A dekóder/demuxer hibát jelzett. | PARTIAL |
| `corrupt_frame` | A dekóder sérültnek jelölt (hibaelrejtéses) képkockát adott. A gap az utolsó és a következő ép képkocka között van. Sérült képkocka soha nem kerül kiválasztásra. | PARTIAL |
| `timestamp_jump` | CFR szakaszban (≥ 5 egyenletes köz után) a megszokott köz ≥ 3-szorosa. | PARTIAL |
| `stream_ended_early` | Az utolsó képkocka > 500 ms-mal a konténer szerinti vég előtt van. | PARTIAL |

**Miért nem jelzünk minden PTS-ugrást?** Az Android képernyőfelvétel VFR: álló képernyőnél nem ír új képkockát, így a több másodperces ugrás normális. Ugrást csak addig egyenletes (CFR) szakaszban jelzünk.

**Mért eset (M2):** egy középen kinullázott MKV-nál a dekóder *egyetlen* képkockát jelölt sérültnek, utána 1,07 s hiányzott **hiba és kivétel nélkül**. Az első változat ezt nem vette észre (SUCCEEDED). Ma `corrupt_frame` gapként és PARTIAL állapotként jelenik meg (`tests/integration/test_m2_frames.py`).

## 4. Kiválasztás (`selection/selector.py`)

### Metrikák (bélyegkép: 160 px széles, szürkeárnyalatos)

- **Élesség**: Laplace-variancia 720 px szélesre normalizálva.
- **Globális különbség**: átlagos abszolút különbség (0–1).
- **Helyi különbség**: 8 × 8 px-es cellák közül a legjobban megváltozott átlaga. A globális átlag vak az apró változásokra, ezért kell külön.
- **Elmozdulás**: fázis-korreláció. A becslést a közös rész maradék különbségével ellenőrizzük; ha az nagy, az eltolás nem hiteles, és az átfedés 0 (konzervatív).

### Döntési szabályok

| Ok | Feltétel | Gap |
| --- | --- | --- |
| `first_frame` | Az első éles, ép képkocka. | – |
| `scene_cut` | Hirtelen (> 0,12), eltolással nem magyarázható változás **eltérő megjelenéssel** (hisztogram-korreláció < 0,8). | nincs |
| `discontinuity` | Ugyanez **hasonló megjelenéssel**: jellemzően túl gyors görgetés. Sérült szomszéd mellett mindig ez (a hisztogram ott nem hiteles). | `fast_motion` |
| `scroll` | Valódi elmozdulás közben az átfedés az utolsó kiválasztottal ≤ 0,5. | ha átfedés < 0,15 |
| `scroll_settled` | A görgetés megállt, és van új tartalom. | – |
| `content_change` | Nyugalomban globális (> 0,01) vagy helyi (> 0,02) változás, legfeljebb 2 kép/s. | – |
| `final_frame` | A felvétel úgy ér véget, hogy az utolsó képkocka új információt hordoz (pl. görgetés közben). | ha nem használható: `blur` |

Ha kiválasztás kellene, de a képkocka homályos vagy sérült, a kérés **függőben marad** az első alkalmas képkockáig. Ha addig az átfedés 0,15 alá csökken, `blur` vagy `corrupt_frame` gap keletkezik.

### Miért összegzett eltolás?

A fázis-korreláció periodikus, ezért fél képmagasságnál nagyobb eltolást tévesen kicsinek láthat. A célátfedés (0,5) éppen ezen a határon van, így a közvetlen összevetés hamis hiányokat adna. Ezért a kiválasztó a **képkockáról képkockára mért kis eltolásokat összegzi** az utolsó kiválasztás óta. Közvetlen becslésre csak megszakadt láncnál (vágás, hiba) esik vissza.

### Példák és határesetek (szintetikus, x264-kódolt, mért eredmények)

| Forgatókönyv | Kiválasztás | Gap |
| --- | --- | --- |
| 1 s állás, 2 s görgetés (25 px/kép), 1 s állás | 6 (első, 4 × scroll ≈ 0,48 átfedéssel, megállás) | – |
| Gyors görgetés (500 px/kép, a kép 78%-a) | minden gyors képkocka (`discontinuity`) | `fast_motion` 0–0,5 s |
| Homályos görgetés (σ = 5) | homályos képkocka nincs | `blur` 0–2,5 s |
| Világos → sötét téma (vágás) | `scene_cut` | – |
| Másik chat ugyanabban a témában | `discontinuity` | `fast_motion` (konzervatív; a vizsgáló ellenőrzi) |
| 5 s változatlan kép | 1 | – |
| Helyben megjelenő reakció | `content_change` | – |
| Folyamatos gépelés a beviteli mezőben | `content_change`, ≥ 500 ms-onként | – |
| Lassú görgetés (2 px/kép), görgetés közben véget ér | első + `final_frame` | – |
| 100 px/kép görgetés (fél képen túl) | 4 képkockánként, 0,38 átfedés | – (az összegzett követés pontos) |

### Kalibrációs mérések

| Mérés | Érték |
| --- | --- |
| Élesség: éles chatkép / σ = 1 / σ = 1,5 / σ = 3 | ≈ 3600–4600 / 155 / 26 / 2 → küszöb 60 |
| Helyi különbség: tömörítési zaj (CRF 16 / CRF 28) | ≤ 0,0014 / ≤ 0,0054 |
| Helyi különbség: időbélyeg / reakció megjelenése | 0,077 / 0,21 → küszöb 0,02 |
| Globális különbség: reakció megjelenése | 0,0007 (a zaj szintjén; ezért kell a helyi mérés) |
| Csúcs-munkakészlet: 10 s / 60 s folyamatos görgetés | 65,0 MiB / 66,6 MiB |

A küszöbök a `profiles/generic/profile.json`-ban vannak, leírásuk a `profiles/generic/README.md`-ben. Valós felvételeken (M8) újrahangolandók.

## 5. Vizsgálati sáv (ROI) – M3 kiegészítés

Profilból megadható sáv (`roi_top_frac`, `roi_bottom_frac`), amelyen a metrikák számolódnak. A nem görgő fejléc és beviteli sáv miatt ROI nélkül az átfedés optimistán torzul. Mérés szintetikus Signal-felvételen (720 × 1600 px, 2400 px görgetés): a kiválasztott képkockák valós átfedése a görgő területen ROI nélkül 0,38–0,40, ROI-val 0,52 (cél: 0,5). Hiány emiatt nem maradt el (nagy ugrásnál a becslés megbízhatatlan, és 0 átfedéssel számol), a ROI a pontosságot javítja. Generikus profil: nincs ROI.

## 6. Ismert korlátok

- A mozgásmodell eltolás (görgetés). Nagyítás, forgatás vagy animáció vágásnak vagy változásnak minősülhet. Ez az irány konzervatív: több kiválasztás, esetleg gap.
- Két azonos témájú chat közti váltás gapet ad (nem vágást). Ez szándékos, a vizsgáló dönt.
- A pozíció a stream idővonalán értendő; a lejátszó által mutatott időtől a konténer kezdőideje eltérhet.
- Nincs checkpointolt folytatás: a `--resume` elölről dolgozik.
- GPU-gyorsítás nincs (`--device cpu`).
