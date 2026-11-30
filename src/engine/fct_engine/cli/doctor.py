"""``doctor`` parancs: a futtatókörnyezet és a külső komponensek felmérése.

Cél:
    Ellenőrizhető környezetjelentés készítése (plan.md 9. szakasz, M0 és
    14. szakasz): Python verzió, FFmpeg, ffprobe, Tesseract és annak
    ``hun``/``eng`` nyelvi adatai.

Felelősség:
    Csak olvas és lekérdez. Semmit nem telepít, nem tölt le, nem módosít
    rendszerbeállítást, és nem nyit hálózati kapcsolatot.

Bemenet:
    PATH, valamint az opcionális ``FCT_FFMPEG``, ``FCT_FFPROBE`` és
    ``FCT_TESSERACT`` környezeti változók (teljes elérési út a programhoz),
    továbbá az ``FCT_TESSDATA`` (a Tesseract nyelvi adatainak mappája, ha
    nem a telepítés saját ``tessdata`` mappáját használjuk).

Kimenet:
    Emberi olvasásra szánt szöveges jelentés vagy ``--json`` esetén JSON a
    stdout-ra. Kilépési kód: 0, ha minden kötelező komponens rendben van;
    5 (részleges eredmény), ha valami hiányzik.

Korlátozások:
    A külső programokat kizárólag shell nélkül, rögzített argumentumlistával
    és időkorláttal indítjuk (plan.md 8. szakasz: subprocess-biztonság).
    A kimenetben nem szerepelhet ügyadat; itt csak verzió- és útvonaladat van.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fct_engine import __version__
from fct_engine.cli.exit_codes import ExitCode
from fct_engine.external_tools import Locator, make_locator

#: A minimálisan elfogadott Python verzió (pyproject ``requires-python``).
MIN_PYTHON: tuple[int, int] = (3, 12)

#: Az OCR-hez kötelező Tesseract nyelvi adatok (plan.md 14. szakasz, M0).
REQUIRED_TESSERACT_LANGUAGES: tuple[str, ...] = ("hun", "eng")

#: Egy verziólekérdezés maximális ideje másodpercben. A külső program
#: lefagyása nem blokkolhatja a doctort; 15 s bőven elég egy ``--version``-höz,
#: hidegindítású víruskereső-ellenőrzéssel együtt is.
PROBE_TIMEOUT_S: float = 15.0

#: A Tesseract nyelvi adatmappáját felülíró környezeti változó neve. Azért
#: van rá szükség, mert a rendszer ``tessdata`` mappája (Program Files)
#: rendszergazdai jog nélkül nem bővíthető, a terv pedig tiltja az
#: adminisztrátori műveleteket; így a ``hun`` adat felhasználói mappában élhet.
TESSDATA_ENV = "FCT_TESSDATA"

#: Típusálnév: egy külső parancsot futtató függvény. Dependency injection
#: céljából paraméter, hogy a tesztek valódi program nélkül is futhassanak.
ProbeRunner = Callable[[Sequence[str]], "str | None"]



@dataclass(frozen=True)
class ComponentStatus:
    """Egy külső komponens felmérésének eredménye.

    Attributes:
        name: A komponens rövid neve (pl. ``"tesseract"``).
        required: Kötelező-e az MVP-hez. Hiánya esetén a doctor 5-ös kóddal lép ki.
        found: Megtaláltuk-e a futtatható állományt.
        path: A megtalált futtatható állomány abszolút útvonala, vagy ``None``.
        version: A verziókimenet első sora, vagy ``None``, ha nem lekérdezhető.
        detail: Emberi olvasásra szánt kiegészítő megjegyzés (pl. „nincs a PATH-on”).
    """

    name: str
    required: bool
    found: bool
    path: str | None = None
    version: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class DoctorReport:
    """A teljes környezetjelentés.

    Attributes:
        engine_version: Az ``fct_engine`` csomag verziója.
        python_version: A futó értelmező verziója (``major.minor.micro``).
        python_executable: A futó értelmező útvonala.
        python_ok: A Python verzió eléri-e a :data:`MIN_PYTHON` határt.
        platform: Operációs rendszer leírás.
        components: Az egyes külső komponensek állapota.
        tesseract_languages: A Tesseract által jelentett nyelvi adatok.
        missing_languages: A kötelező, de hiányzó nyelvi adatok.
        tessdata_dir: Az ``FCT_TESSDATA`` szerinti nyelvi adatmappa, vagy
            ``None``, ha a Tesseract saját alapértelmezett mappáját használjuk.
    """

    engine_version: str
    python_version: str
    python_executable: str
    python_ok: bool
    platform: str
    components: tuple[ComponentStatus, ...]
    tesseract_languages: tuple[str, ...] = field(default_factory=tuple)
    missing_languages: tuple[str, ...] = field(default_factory=tuple)
    tessdata_dir: str | None = None

    @property
    def ok(self) -> bool:
        """Igaz, ha minden kötelező feltétel teljesül (Python, programok, nyelvek)."""
        components_ok = all(c.found for c in self.components if c.required)
        return self.python_ok and components_ok and not self.missing_languages

    def to_dict(self) -> dict[str, object]:
        """JSON-szerializálható szótárrá alakítja a jelentést.

        Returns:
            A mezőket és a számított ``ok`` értéket tartalmazó szótár.
            A ``schema`` kulcs a kimenet formátumverzióját jelöli, hogy a
            gépi feldolgozók (C# GUI, szkriptek) eltérést észlelhessenek.
        """
        data = asdict(self)
        data["ok"] = self.ok
        data["schema"] = "fct.doctor/1"
        return data


def run_probe(command: Sequence[str]) -> str | None:
    """Lefuttat egy verzió-/állapotlekérdező parancsot biztonságosan.

    A parancsot shell nélkül, argumentumlistaként indítjuk; a stdin le van
    zárva, így interaktív bekérés nem akaszthatja meg a futást.

    Args:
        command: A teljes argumentumlista; az első elem a program útvonala.

    Returns:
        A program kimenete (stdout, vagy ha az üres, a stderr) szövegként,
        illetve ``None``, ha a program nem indítható, időtúllépés történt.
        Nem nulla kilépési kód esetén is visszaadjuk a kimenetet, mert egyes
        programok a verziót hibakóddal együtt írják ki.
    """
    args, cwd = list(command), None
    if "--tessdata-dir" in args:
        # Az útvonal munkakönyvtárként megy át (Unicode), az argumentum „.” –
        # a Tesseract ANSI-ra alakítja az argumentumokat (ő/ű elveszne).
        position = args.index("--tessdata-dir") + 1
        cwd, args[position] = args[position], "."
    try:
        completed = subprocess.run(
            args,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            # Egyes eszközök nem UTF-8 kódlappal írnak; a hibás bájtokat
            # cseréljük, mert a doctor kimenete csak tájékoztató jellegű.
            encoding="utf-8",
            errors="replace",
            timeout=PROBE_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        # A program időközben eltűnt vagy az útvonal érvénytelen.
        return None
    except PermissionError:
        # Nincs futtatási jog (pl. ACL); ezt hiányként kezeljük.
        return None
    except subprocess.TimeoutExpired:
        # A lefagyott külső program nem akaszthatja meg a felmérést.
        return None
    return completed.stdout or completed.stderr


def first_line(text: str | None) -> str | None:
    """Visszaadja a szöveg első nem üres sorát.

    Args:
        text: Tetszőleges többsoros szöveg vagy ``None``.

    Returns:
        Az első nem üres, szélein levágott sor, vagy ``None``, ha nincs ilyen.
    """
    if not text:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return None


def parse_tesseract_languages(output: str | None) -> tuple[str, ...]:
    """Feldolgozza a ``tesseract --list-langs`` kimenetét.

    Példa bemenet::

        List of available languages in "C:/.../tessdata/" (2):
        eng
        osd

    Args:
        output: A parancs nyers kimenete vagy ``None``.

    Returns:
        A nyelvkódok rendezett, ismétlés nélküli sorozata. A fejlécsort
        (``List of available languages ...``) kihagyjuk.
    """
    if not output:
        return ()
    languages: set[str] = set()
    for line in output.splitlines():
        stripped = line.strip()
        # A fejléc és az üres sorok nem nyelvkódok.
        if not stripped or stripped.lower().startswith("list of available languages"):
            continue
        # A nyelvkódok szóköz nélküli tokenek; más formájú sor (pl.
        # figyelmeztetés) nem kerülhet hamisan a nyelvek közé.
        if " " in stripped:
            continue
        languages.add(stripped)
    return tuple(sorted(languages))


def _probe_component(
    name: str,
    version_args: Sequence[str],
    locator: Locator,
    runner: ProbeRunner,
    on_path: Callable[[str], str | None],
) -> ComponentStatus:
    """Megkeres és lekérdez egy kötelező külső programot.

    Args:
        name: A program neve (pl. ``"ffmpeg"``).
        version_args: A verziólekérdezés argumentumai (pl. ``["-version"]``).
        locator: Programkereső függvény.
        runner: Parancsfuttató függvény.
        on_path: PATH-kereső, csak a „PATH-on kívül található” megjegyzéshez.

    Returns:
        A komponens állapota. Ha a program megvan, de a verzió nem
        lekérdezhető, ``found`` igaz marad, a ``detail`` jelzi a problémát.
    """
    path = locator(name)
    if path is None:
        return ComponentStatus(name=name, required=True, found=False, detail="nem található")
    version = first_line(runner([path, *version_args]))
    detail: str | None = None
    if on_path(name) is None:
        # A PATH-on kívüli program működik, de a későbbi szkripteknek és a
        # GUI-nak explicit útvonalat kell majd kapniuk; ezért jelezzük.
        detail = "nincs a PATH-on, tartalék útvonalon található"
    if version is None:
        detail = "a verzió nem kérdezhető le"
    return ComponentStatus(
        name=name, required=True, found=True, path=path, version=version, detail=detail
    )


def collect_report(
    locator: Locator | None = None,
    runner: ProbeRunner = run_probe,
    on_path: Callable[[str], str | None] = shutil.which,
    tessdata_dir: str | None = None,
    is_dir: Callable[[str], bool] = lambda p: Path(p).is_dir(),
) -> DoctorReport:
    """Összegyűjti a teljes környezetjelentést.

    Args:
        locator: Programkereső; ``None`` esetén :func:`make_locator` alapértéke.
        runner: Külső parancsot futtató függvény (dependency injection).
        on_path: PATH-kereső a megjegyzésekhez.
        tessdata_dir: Egyedi Tesseract nyelvi adatmappa; ``None`` vagy üres
            esetén a Tesseract alapértelmezett mappája érvényes.
        is_dir: Mappalétezés-ellenőrző (tesztekben helyettesíthető).

    Returns:
        A kitöltött :class:`DoctorReport`. Ha az egyedi mappa nem létezik,
        minden kötelező nyelv hiányzónak számít – nem esünk vissza csendben a
        rendszermappára, mert a későbbi OCR is a beállított mappát használná.
    """
    locate = locator if locator is not None else make_locator()
    tessdata = tessdata_dir or None

    components = (
        _probe_component("ffmpeg", ["-version"], locate, runner, on_path),
        _probe_component("ffprobe", ["-version"], locate, runner, on_path),
        _probe_component("tesseract", ["--version"], locate, runner, on_path),
    )

    # A nyelvi adatokat csak akkor kérdezzük le, ha a Tesseract megvan;
    # különben minden kötelező nyelv hiányzónak számít.
    languages: tuple[str, ...] = ()
    tesseract = components[2]
    if tesseract.found and tesseract.path is not None:
        if tessdata is None:
            languages = parse_tesseract_languages(runner([tesseract.path, "--list-langs"]))
        elif is_dir(tessdata):
            # A --tessdata-dir kapcsoló a megadott mappát használja; a
            # Tesseract ekkor kizárólag az ott lévő nyelveket látja.
            languages = parse_tesseract_languages(
                runner([tesseract.path, "--tessdata-dir", tessdata, "--list-langs"])
            )
            # (A run_probe a --tessdata-dir útvonalát munkakönyvtárként adja át –
            # ékezetes, ANSI-n kívüli útvonalnál is működjön; lásd ocr.tesseract.)
    missing = tuple(lang for lang in REQUIRED_TESSERACT_LANGUAGES if lang not in languages)

    return DoctorReport(
        engine_version=__version__,
        python_version=platform.python_version(),
        python_executable=sys.executable,
        python_ok=sys.version_info[:2] >= MIN_PYTHON,
        platform=platform.platform(),
        components=components,
        tesseract_languages=languages,
        missing_languages=missing,
        tessdata_dir=tessdata,
    )


def format_text(report: DoctorReport) -> str:
    """Emberi olvasásra szánt, magyar nyelvű szöveges jelentést készít.

    Args:
        report: A kiírandó jelentés.

    Returns:
        Többsoros szöveg, sorvége nélkül.
    """
    mark = {True: "OK  ", False: "HIBA"}
    lines = [
        f"FCT doctor – fct_engine {report.engine_version}",
        f"Platform: {report.platform}",
        f"[{mark[report.python_ok]}] Python {report.python_version} ({report.python_executable})",
    ]
    for comp in report.components:
        info = comp.version or "-"
        where = f" [{comp.path}]" if comp.path else ""
        note = f" – {comp.detail}" if comp.detail else ""
        lines.append(f"[{mark[comp.found]}] {comp.name}: {info}{where}{note}")
    langs = ", ".join(report.tesseract_languages) or "-"
    source = f" ({TESSDATA_ENV}={report.tessdata_dir})" if report.tessdata_dir else ""
    lines.append(f"[{mark[not report.missing_languages]}] Tesseract nyelvek: {langs}{source}")
    if report.missing_languages:
        lines.append(f"       Hiányzó kötelező nyelvek: {', '.join(report.missing_languages)}")
    verdict = "minden kötelező komponens rendben" if report.ok else "hiányzó komponens(ek)"
    lines.append(f"Összegzés: {verdict}")
    return "\n".join(lines)


def run_doctor(as_json: bool = False) -> ExitCode:
    """A ``doctor`` alparancs belépési pontja.

    Args:
        as_json: Igaz esetén JSON kimenet, egyébként magyar szöveges jelentés.

    Returns:
        :attr:`ExitCode.SUCCESS`, ha minden kötelező komponens rendben van,
        különben :attr:`ExitCode.PARTIAL_RESULT`.
    """
    report = collect_report(tessdata_dir=os.environ.get(TESSDATA_ENV))
    if as_json:
        # ensure_ascii=False: az ékezetes megjegyzések olvashatók maradnak;
        # a fogyasztók UTF-8-at várnak (plan.md 3. szakasz – IPC is UTF-8).
        sys.stdout.write(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(format_text(report) + "\n")
    return ExitCode.SUCCESS if report.ok else ExitCode.PARTIAL_RESULT
