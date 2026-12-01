# Opcionális AI OCR (M10)

**Kinek szól:** vizsgálóknak és fejlesztőknek, akik eldöntik, használják-e az AI-javaslatot.

A plan.md M10 szakasza a MiniCPM-OCR(-HUN) modellhez kér külön adaptert, a következő feltételekkel:
- A baseline-t be kell fagyasztani.
- Ugyanazon a vak tesztkészleten mérni kell a hozzáadott értéket és a hallucinációkat.
- Az AI által előállított szöveg csak elkülönített javaslat lehet, forrással, modellverzióval és review státusszal.
- AI nélkül a hagyományos pipeline változatlanul működik.

## 1. Mit csinál és mit nem

| | |
| --- | --- |
| **Csinál** | A vizsgáló kérésére a modell felolvassa az üzenet forráskivágását: ugyanazt a törzsrégiót, amelyet a Tesseract, a lábléc letakarásával. Az eredmény egy **javaslat** az `ai_suggestions` táblában. |
| **Nem csinál** | Nem írja felül a nyers OCR-t (`text_candidate`) és a vizsgálói javítást. Nem fut a feldolgozásban (`process`). Nem tölt le modellt. Nem csatlakozik más géphez. Nem hagy jóvá semmit. |
| **Átvétel** | Csak vizsgálói döntéssel, indoklással. Ez egy szokásos review „update” esemény, és a döntéssel egy tranzakcióban jön létre. A státusz „ellenőrizendő” lesz (mentés ≠ jóváhagyás). Az előzményben az AI-eredet, a modell és a javaslat azonosítója látszik. |
| **Kikapcsolva** | A GUI-ban alapból ki van kapcsolva (AI menü). Kikapcsolva semmilyen AI-kérés nem megy ki, és a hagyományos lánc be sem tölti az AI-modult (ADR 0004). |

## 2. Felépítés

| Elem | Hol |
| --- | --- |
| Helyi futtató kliens (csak loopback, proxy és átirányítás tiltva, méret- és időkorlát) | `fct_engine/ai/local_endpoint.py` |
| MiniCPM-OCR adapter (Ollama `/api/chat`; temperature 0, seed 0, `think: false`, tokenkorlát 384; rögzített, verziózott prompt) | `fct_engine/ai/minicpm.py` |
| Gyanújelzések (hallucináció-minták) | `fct_engine/ai/guards.py` |
| Javaslat előállítása, listázása, átvétele és elutasítása | `fct_engine/ai/suggestions.py` |
| Adatmodell (append-only táblák + védő triggerek) | `storage/sql/0007_ai_suggestions.sql` |
| CLI | `python -m fct_engine ai status / suggest / list / accept / reject` |
| IPC | `ai_status`, `ai_list`, `ai_accept`, `ai_reject`, `ai_suggest` (háttérfeladat) |
| GUI | AI menü (kapcsoló), „AI-javaslatok” panel a review szerkesztőben |
| Döntés a helyi futtatóról | [adr/0004-ai-local-runtime.md](adr/0004-ai-local-runtime.md) |

**Javaslatonként rögzített adatok:**
- a forrás: az observation és a régió;
- a modellnek átadott PNG SHA-256 lenyomata;
- a futtató verziója, a modell neve és lenyomata;
- a prompt lenyomata és a paraméterek;
- a nyers kimenet, az összevetés a munkaváltozattal, a jelzések;
- a státusz, a futásidő, a vizsgáló.

Az auditba chat tartalom nem kerül.

**Gyanújelzések:**

| Jelzés | Jelentés |
| --- | --- |
| `truncated` | a kimenet a tokenkorlátnál megszakadt |
| `repetition` | ismétlődő sor vagy önismétlő szöveg |
| `prompt_echo` | a kimenet a kérés szövegét tartalmazza |
| `text_where_ocr_empty` | a hagyományos OCR üres, a modell mégis szöveget ad |
| `much_longer_than_ocr` | a javaslat jóval hosszabb az OCR-szövegnél |

A jelzések heurisztikák: a jelzés nélküli javaslat is lehet hibás.

## 3. Befagyasztott baseline

[benchmark/baseline/m9-baseline.json](../benchmark/baseline/m9-baseline.json) rögzíti a következőket:
- az M9 lezárásának commitját (`38bba30`);
- az OCR-beállítást (Tesseract hun+eng, `gray_norm`, PSM 6, `OCR_PIPELINE_VERSION = 3`) és a `RECON_VERSION = 4` értéket;
- a mérési jelentések SHA-256 lenyomatát.

Az AI a baseline-t nem módosítja.

## 4. Mérés

Szkript: [benchmark/run_ai_benchmark.py](../benchmark/run_ai_benchmark.py). Az AI ugyanazokat a képeket kapja, mint a Tesseract.

- **A) Kivágásszintű mérés:** a szintetikus OCR-mintákon (`tests/synthetic_text`, kicsinyített készlet: 120 minta, köztük 6 üres és 6 csak emojit tartalmazó). Az üres kivágás a hallucináció legtisztább próbája, mert ott a helyes kimenet az üres szöveg.
- **B) Üzenetszintű mérés:** az e2e benchmark **vak** részein (Signal `e2e-v1`, WhatsApp `e2e-whatsapp-v3`, Viber `e2e-viber-v3`), a forrásalapú párosítással egyértelműen azonosított, teljesen látható üzeneteken. A ground truth a generátor szövege.

**Mérőszámok:**
- CER/WER;
- mintánként: az AI jobb, rosszabb vagy azonos a baseline-nál;
- **kitalált szó**: a kimenet olyan szava, amely a referenciában nem szerepel;
- **üres kivágásra adott szöveg**;
- a jelzések pontossága és fedése a súlyos (CER > 0,5) hibákhoz mérve.

## 5. Eredmény

Jelentés: [ai-minicpm-2026-12-01.md](../benchmark/reports/ai-minicpm-2026-12-01.md).
- Modell: `hf.co/openbmb/MiniCPM-OCR-1.0-gguf:latest`, lenyomata `1e5957df…`.
- Futtató: Ollama 0.40.17, CPU.
- Prompt: `fct-ocr-hu/1`.

**B) Vak e2e készletek, 393 egyértelműen párosított, teljesen látott üzenet** (Signal 137, Viber 136, WhatsApp 120):

| Mérőszám | MiniCPM-OCR | Baseline (Tesseract) |
| --- | --- | --- |
| CER | 2,47% | **0,11%** |
| WER | 11,7% | **0,38%** |
| Kitalált (a referenciában nem szereplő) szó | 357 / 3169 (11,3%) | 10 / 3169 (0,3%) |
| AI jobb / rosszabb / azonos (üzenetenként) | **0 / 177 / 216** | – |
| Gyanújelzést kapott javaslat | 0 | – |
| Átlagos futásidő | 2,2 s / üzenet | – |

**A) Szintetikus OCR-minták, 120 kivágás:**

| Kategória | AI jobb / rosszabb / azonos | Megjegyzés |
| --- | --- | --- |
| ékezetes (36) | 0 / 30 / 6 | AI CER 8,9%, baseline 0% (ő→ó/ö, ű→ü, í→i) |
| számok (18) | **8** / 0 / 10 | a baseline CER-je 2,9%, az AI-é 0% |
| vegyes HU/EN (12) | **6** / 0 / 6 | a baseline CER-je 1,9%, az AI-é 0% |
| dátum, emoji (30) | 0 / 0 / 30 | mindkettő hibátlan |
| többsoros (12) | 0 / 12 / 0 | sortörés-összevonás, ékezet |
| **üres és csak emoji (12)** | 0 / **12** / 0 | **mind a 12-re kitalált szöveget adott**, 2 esetben végtelen ismétlést (a tokenkorlát vágta el). Mind a 12-t jelzés jelölte, és helyes kimenetet egy jelzés sem jelölt. |

**Értékelés:**
- **Hozzáadott érték:** a vak üzenetkészleten nincs. Egyetlen üzenetnél sem jobb a baseline-nál, és 45%-ban rosszabb. A hiba szinte teljesen a magyar ékezet (ő/ű) elvesztése. A szintetikus kivágásokon a számok és a vegyes szöveg egy részén javít, mert ott a Tesseract téved.
- **Hallucináció:** kitalált szöveg ott jelenik meg, ahol nincs szöveg. Ezt a gyanújelzések megbízhatóan jelölték (12/12, téves jelzés nélkül).
- Az ékezetcsere viszont **nem kap jelzést**: hihető, de hibás szöveg. A vizsgálónak csak a kivágással való összevetés segít.
- **Ajánlás:** a jelenlegi (nem magyarított) modell magyar chatre **nem ajánlott**. Az AI alapból kikapcsolva marad. Érdemi javulás a magyar finomhangolt modelltől (MiniCPM-OCR-HUN) várható; egy új modell ugyanezzel a szkripttel, ugyanezen a vak készleten mérhető.

## 6. Korlátok

- **Szintetikus felület és ground truth.** Valódi felvételen nem mértünk.
- **A modell a magyar ékezetekkel gyenge.** Az ő/ű betűt rendszeresen ó/ö/ü betűre cseréli. A magyar finomhangolás (MiniCPM-OCR-HUN, LoRA) még nem készült el; a mért modell az eredeti, nem magyarított modell.
- **CPU-n lassú.** Kivágásonként kb. 2 s, elszabadult kimenetnél a tokenkorlátig (kb. 30 s).
- **A modell azonosítása a futtató közlésén alapul** (Ollama digest). A GGUF-fájl független hash-ellenőrzése még nincs.
- **Telepítés:** az Ollama és a modell nem része az FCT csomagnak. Telepítésük és a helyi port védelme a gép kezelőjének feladata.
