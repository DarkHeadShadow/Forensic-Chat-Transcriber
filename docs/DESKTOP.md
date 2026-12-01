# Grafikus felület és IPC (M7)

Ez a dokumentum a Windows felületet (`FCT.exe`, C# WPF) és a Python workerrel folytatott kommunikációt írja le. Követelmények: plan.md 3., 7., 15. szakasz és M7; arculat: docs/BRANDING.md (B1–B6); döntés: [ADR 0001](adr/0001-ipc.md).

## 1. Felépítés

```text
FCT.exe (WPF, MVVM)                       Python worker (fct_engine worker)
 ├─ FCT.UI    – nézetek, téma, szövegek     ├─ ipc/protocol.py – boríték, verzió
 └─ FCT.Core  – IPC kliens, nézetmodellek ─►├─ ipc/worker.py   – parancsok, feladatok
             JSON Lines (stdin/stdout)       └─ review / export / process szolgáltatások
```

- **A worker az ügyadatbázis egyetlen írója.** A felület SQL-t nem futtat (ADR 0001, 7. pont), minden adatot a workertől kap. Fájlt csak olvasásra nyit meg: a képkocka-PNG-t, a kivágást és a videót, zárolás nélkül.
- **Nincs NuGet csomag.** A desktop megoldás kizárólag a .NET SDK beépített könyvtáraira épül. A `src/desktop/NuGet.config` minden csomagforrást töröl, így a fordítás hálózat nélkül fut. A tesztekhez saját futtató készült (`FCT.Tests`).
- A tervezett `FCT.Data` (közvetlen, read-only SQLite olvasás) projekt **elmaradt**. Ehhez NuGet csomag kellene, és az IPC-n át minden szükséges adat elérhető.

## 2. IPC protokoll

A boríték: `schema_version` (1), `request_id`, `job_id`, `type`, `payload` – soronként egy JSON objektum, UTF-8, BOM nélkül. A szerződés: [contracts/ipc.schema.json](../contracts/ipc.schema.json).

| Irány | Típus | Tartalom |
| --- | --- | --- |
| GUI → worker | `start` | `payload.command`: `hello`, `case_create`, `case_open`, `case_info`, `list_messages`, `message_detail`, `frames`, `search`, `export`, `verify_export`, `ingest`*, `process`*, `shutdown`; M10 (opcionális AI): `ai_status`, `ai_list`, `ai_accept`, `ai_reject`, `ai_suggest`* |
| GUI → worker | `review_update` … `review_history` | a review művelet paraméterei (docs/REVIEW.md) |
| GUI → worker | `cancel` | `job_id` (vagy `payload.target_request_id`) |
| worker → GUI | `result` / `error` | a kérés `request_id`-jával; hiba: `code`, `message`, `details`, `exit_code` |
| worker → GUI | `progress` | `stage` (`frames`/`layout`/`ocr`/`reconstruct`/`ai_suggest`), `done`, `secondary` |
| worker → GUI | `heartbeat` | rendszeres életjel (`state`, futó `jobs`), üres `request_id` |

\* **Háttérfeladat.** Három lépésben válaszol:
1. Azonnal visszaküld egy `result {accepted: true}` üzenetet a `job_id`-val.
2. Futás közben `progress` üzeneteket küld.
3. A végén `result` vagy `error` üzenet jön `final: true` jelöléssel.

Egyszerre egy feladat futhat; párhuzamos kérésre a válasz `ipc_busy`.

**Hibakezelés:**

| Helyzet | Viselkedés |
| --- | --- |
| Eltérő `schema_version` a workernél | `ipc_schema_mismatch` hiba, a worker **3-as kóddal leáll**. |
| Eltérő `schema_version` a kliensnél | A kliens leállítja a workert, és összeomlásként jelez („nincs legjobb igyekezet”). |
| Hibás JSON vagy boríték | `ipc_invalid_message` hiba; a munkamenet folytatódik. |
| A worker kilépett | Folyamat-kilépés esemény. Minden függő kérés `WorkerCrashedException`-nel zárul, a felület piros hibasávot mutat „Motor újraindítása” gombbal. |
| A worker nem válaszol | Ha 20 másodpercig nem érkezik heartbeat, lefagyottnak minősül, és a kliens leállítja. |
| Megszakítás | A `cancel` a pipeline `cancel_check`-jét állítja. A futó lépés `CANCELLED` lesz, a válasz `cancelled` hiba (130-as kód); `--resume`-mal folytatható. |

**Diagnosztika:** a worker stderr-je csak technikai adatot tartalmaz (üzenettípus, hibakód, kivételtípus), chat szöveget nem. A kliens az utolsó 50 sort őrzi meg.

A worker helyét a következő sorrendben keresi a kliens:
1. `FCT_PYTHON` és `FCT_ENGINE_ROOT` környezeti változó;
2. ennek hiányában az alkalmazás mappájától felfelé az első `.venv\Scripts\python.exe` + `src\engine\fct_engine` pár (fejlesztői elrendezés; a telepítőcsomag: M8).

## 3. Felület

| Terület | Tartalom |
| --- | --- |
| Bal oldal | A jóváhagyott logó világos panelen (B3, B4); bizonyítékok; feldolgozás (profil, OCR-nyelvek, indítás, megszakítás); export (formátum, változat). |
| Közép | **Pontos képkocka:** a forrás PNG a befoglalóval, előző/következő képkocka, nagyítás. **Videó:** PTS szerinti, közelítő pozicionálás; a pontos forrás mindig a PNG. |
| Jobb oldal | Szűrők (státusz, irány, szöveg ékezet nélkül is, dátum), számlálók, előző/következő ellenőrizendő, kötegelt jóváhagyás; üzenetlista buborékokkal; review szerkesztő. |

**A review szerkesztő elemei:**
- a nyers OCR (csak olvasható) mellett a szerkeszthető munkaváltozat;
- feladó és idő, mindkettő ismeretlennek jelölhető;
- irány;
- kötelező indoklás;
- műveletek: Mentés, Elvetés, Jóváhagyás, Kizárás, Eredeti visszaállítása;
- források, a kivágással és a „Ugrás a forrásra” gombbal;
- előzmény.

**Munkafolyamat-szabályok (plan.md 15.):**
- A mentés és a jóváhagyás külön gomb. Mentetlen módosítással nem lehet jóváhagyni.
- Ha mentetlen módosítás van, az állapotsor jelzi. Üzenetváltáskor és kilépéskor megerősítést kér.
- Elavult revíziónál a felület figyelmeztet és betölti a friss állapotot. A vizsgáló saját, még nem mentett szerkesztése megmarad, így ellenőrizheti és újra mentheti; más javítása nem íródik felül.
- **Kötegelt jóváhagyás:**
  - csak a kijelölt, ellenőrizendő üzenetekre vonatkozik;
  - előnézeti ablakot mutat, amelyben az alapértelmezett gomb a „Mégse”;
  - rekordonként külön IPC művelettel fut, így minden rekord külön review eseményt és audit bejegyzést kap.
- A státusz szöveggel és ikonnal is jelölt, nem csak színnel. Az ismeretlen feladó és idő „⚠” jelzést kap.
- **Szerkezeti javítás a felületen:**
  - összevonás: két kijelölt, szomszédos üzenet;
  - szétválasztás: a munkaváltozat szövegében egy csak `---` tartalmú sor jelöli a részhatárt;
  - átsorolás: ▲ Fel / ▼ Le;
  - hiányzó üzenet felvétele: téglalap húzása a képkockán, majd szöveg és irány megadása, „Felvétel a kijelölt után”. A forrás képkocka és téglalap; a worker hash-ellenőrzött kivágást készít.
  - Mindegyik indokot kér, és új review eseményként naplózódik.
- Gyorsbillentyűk:

  | Billentyű | Művelet |
  | --- | --- |
  | Ctrl+S | mentés |
  | Alt+↑ / Alt+↓ | előző / következő ellenőrizendő üzenet |
  | Alt+← / Alt+→ | előző / következő képkocka |

**Nyelv és téma.** Alapértelmezés magyar, választható angol; sötét vagy világos téma. Mindkettő futás közben vált (`DynamicResource`), és a beállításokban megmarad.

**Újranyitás.** Az utoljára megnyitott ügy induláskor automatikusan újranyílik. A parancssori `--case` ezt felülírja.

**Beállítások.** Helyük `%APPDATA%\FCT\settings.json`: az utolsó ügy mappája, a nyelv és a téma. Chat tartalom nem kerül bele.

**Parancssor:**

```powershell
FCT.exe [--case <ügymappa>] [--lang hu|en] [--theme dark|light]
```

**Olvashatóság (felhasználói visszajelzés alapján):** a sötét témában a rendszer saját, világos alapú vezérlőin (legördülő lista és elemei, menü, fülfejléc, buboréksúgó) olvashatatlan volt a világos betű.
- **Gyökérok:** egy implicit `TextBlock`-stílus a téma szövegszínét kényszerítette mindenhová, és az Aero2 téma a fül tartalmát feketére állította.
- **Javítás:**
  - az implicit szövegstílus megszűnt;
  - a világos alapú vezérlők szövege mindig sötét (`Fct.Brush.ControlText`);
  - a fül tartalma a téma szövegszínét kapja;
  - a státuszjelvényeken sötét szöveg jelenik meg;
  - a listaelemeknek saját kijelölésszínük van;
  - a figyelmeztető, hiba- és kiemelő szöveg színe témához igazított.
- **Ellenőrzés** (`ContrastTests`):
  - minden szöveg–háttér pár legalább 4,5:1 (WCAG AA) mindkét témában, a rendszer világos vezérlőhátterein is;
  - élő WPF-teszt bizonyítja, hogy a legördülő elem, a menüpont és a fülfejléc szövege sötét, a fül tartalmáé pedig a téma színe.

## 4. Arculat (B1–B6)

| # | Megvalósítás |
| --- | --- |
| B1 | `ApplicationIcon` = `assets\icons\FCT.ico`. Az ikon és a logó **linkelt** erőforrás: nincs másolat, az eredeti fájl nem módosul. Ezt teszt ellenőrzi, a `SHA256SUMS` jegyzékkel együtt. |
| B2 | Minden ablak ikonja a közös `Fct.Window` stílusból jön (címsor, tálca). |
| B3 | Indítókép a logóval; főablak-fejléc logóval; Névjegy ablak logóval (`Stretch="Uniform"`). |
| B4 | A logó minden témában világos panelen jelenik meg (`Fct.Brush.LogoPanel`), mert a sötétkék felirata sötét háttéren nem olvasható. |
| B5 | A paletta `ResourceDictionary`-ben van (`Themes/Dark.xaml`, `Themes/Light.xaml`), a jóváhagyott színekkel. Teszt ellenőrzi. |
| B6 | Lásd az alábbi bontást. |

**B6 (DPI):**
- Az `app.manifest` PerMonitorV2 DPI-tudatosságot kér, rendszergazdai jog nélkül (`asInvoker`).
- Rendertesztet készült 100/125/150/200%-on: a Névjegy ablak és a főablak arányos, a logó nem üres és nem torzul.
- **Korlát:** a valódi Windows-méretezés átállítása és a monitorok közti áthúzás kézi ellenőrzés. A rendszerbeállítás nem módosítható automatikusan.

## 5. Tesztek (`FCT.Tests`)

Saját futtató; a `scripts/test.ps1` része. Kihagyás (SKIP) csak hiányzó külső eszköznél történik, és külön jelölve jelenik meg.

| Csoport | Ellenőrzés |
| --- | --- |
| IPC | Boríték-ellenőrzés; verzióhiba mindkét irányban; worker-összeomlás felismerése; háttérfeldolgozás megszakítása valódi workerrel; elavult revízió a valódi workeren. |
| Nézetmodell (hamis worker) | Szűrők és számlálók; mentetlen-őr; a mentés indokkal és revízióval; jóváhagyás mentés előtt tiltva; ütközésnél a szerkesztés megtartva; kötegelt jóváhagyás előnézettel; forrásra ugrás és befoglaló; összeomlás-sáv; nyelvváltás; összevonás, szétválasztás, átsorolás, kézi felvétel. |
| Erőforrások | HU/EN kulcsazonosság és teljesség; minden pipeline-jelzésnek van felirata; a jóváhagyott paletta; arculati fájlok változatlanok; manifest. |
| DPI | Renderteszt 4 nagyításon. |
| Kontraszt | WCAG AA (4,5:1) minden szöveg–háttér páron, mindkét témában; élő ellenőrzés a legördülő listán, menün és fülön. |
| Smoke (UI Automation) | A valódi `FCT.exe` és a valódi worker egy feldolgozott szintetikus ügyön. A lépések: <br>• indítás; <br>• üzenet kiválasztása; <br>• forrásra ugrás (képkocka és befoglaló), előző/következő képkocka; <br>• ékezetes szerkesztés és mentetlen-jelzés; <br>• mentés, majd jóváhagyás; <br>• nyelvváltás; <br>• kilépés, majd újranyitás a beállításokból: a javítás megmaradt; <br>• audit lánc ép. Váratlan párbeszédablak azonnali hibát okoz. |

## 6. Korlátok

- A videó pozicionálása közelítő (a lejátszó kulcskockára ugrik). A pontos forrás mindig a képkocka-PNG; ezt a felület ki is írja.
- A kötegelt művelet jelenleg a jóváhagyás. A kötegelt mezőjavítás (például ugyanaz a csere több üzenetben) nem része az MVP-nek.
- A szegmensek összekapcsolása vizsgálói műveletként még nincs; a plan.md 15. szakaszának műveletlistája nem tartalmazza.
- Egy már átsorolt vagy kézzel felvett üzenet szerkezeti visszavonása a felületen az inverz művelettel történik (lásd docs/REVIEW.md).
- A valódi Windows DPI-beállítás és a monitorváltás kézi ellenőrzés.
