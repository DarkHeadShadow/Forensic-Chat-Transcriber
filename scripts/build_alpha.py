"""Alpha csomag összeállítása – HELYBEN, hálózat és publikálás nélkül (M8).

Cél:
    Egy mappában (és ZIP-ben) futtatható, hálózat nélkül telepíthető alpha
    csomag a ``dist/`` alá (Gitből kizárva). Semmit nem publikál, nem tölt
    le és nem telepít (plan.md 1. és 8. szakasz; Inno Setup csak jóváhagyott
    csomagolásnál – ez nem telepítő, hanem kicsomagolható mappa).

Tartalom (``dist/FCT-<verzió>/``):
    - ``app/``      – FCT.exe (keretrendszer-függő .NET 10 WPF, Release);
    - ``python/``   – Python 3.13 értelmező és szűrt standard könyvtár (PSF);
    - ``site/``     – a futásidejű csomagok (PyAV, NumPy, OpenCV-headless) a
                      fejlesztői környezetből; minden fájl a csomag saját
                      dist-info RECORD-ja szerinti SHA-256-tal ellenőrizve;
    - ``engine/``   – az fct_engine forrása;
    - ``profiles/``, ``assets/`` (változatlan arculat + SHA256SUMS),
      ``models/tessdata/`` (hun, eng, osd – a profil modell-lenyomataival
      ellenőrizve), ``contracts/``, ``docs/`` (felhasználói és kiadási leírás,
      licencek, SBOM), ``samples/`` (szintetikus bemutató videó);
    - ``FCT.cmd`` (indító), ``FCT-check.cmd`` (önellenőrzés – VM-ben is);
    - ``SHA256SUMS`` – a csomag minden fájljának lenyomata.

Nem része a csomagnak (előfeltétel a célgépen, docs/RELEASE.md):
    .NET 10 Desktop Runtime; FFmpeg/ffprobe (a GPL-es fejlesztői build nem
    terjeszthető jogi döntés nélkül); Tesseract 5.5 (a nyelvi adatok benne).

Használat::

    .venv/Scripts/python.exe scripts/build_alpha.py
"""

from __future__ import annotations

import base64
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "engine"))

from fct_engine import __version__  # noqa: E402

#: A csomag neve.
NAME = f"FCT-{__version__}"

#: Futásidejű csomagok a site-packages-ből (mappák és dist-info).
#: A PyAV szándékosan NINCS a listán: a kerékcsomag GPL-es FFmpeg-részeket
#: (x264/x265) tartalmaz, ezért külön telepítendő komponens (ADR 0005,
#: docs/COMPONENTS.md). A ``--with-pyav`` kapcsolóval kerül be; az így épült csomag
#: egésze GPL-3.0 szerint terjeszthető, a források mellékelésével (licenses/).
RUNTIME_PACKAGES = ["numpy", "opencv_python_headless"]
PYAV_PACKAGES = ["av"]

#: A standard könyvtárból kihagyott részek (teszt, GUI, dokumentáció).
STDLIB_SKIP = {"site-packages", "test", "idlelib", "tkinter", "turtledemo", "__pycache__",
               "ensurepip", "venv", "lib2to3", "pydoc_data"}


def sha256(path: Path) -> str:
    """Fájl SHA-256 lenyomata."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def copy_python(target: Path) -> None:
    """Az alap Python értelmező és szűrt standard könyvtára."""
    cfg = (ROOT / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8")
    home = Path(next(line.split("=", 1)[1].strip() for line in cfg.splitlines()
                     if line.startswith("home")))
    target.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python313.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        if (home / name).is_file():
            shutil.copy2(home / name, target / name)
    shutil.copytree(home / "DLLs", target / "DLLs",
                    ignore=shutil.ignore_patterns("_tkinter*", "tcl*", "tk*"))
    shutil.copytree(home / "Lib", target / "Lib",
                    ignore=lambda _d, names: [n for n in names if n in STDLIB_SKIP])


def copy_runtime_site(target: Path) -> list[str]:
    """A futásidejű csomagok átmásolása RECORD szerinti hash-ellenőrzéssel."""
    site = ROOT / ".venv" / "Lib" / "site-packages"
    target.mkdir(parents=True)
    copied: list[str] = []
    for package in RUNTIME_PACKAGES:
        info = next(site.glob(f"{package}-*.dist-info"))
        with (info / "RECORD").open(encoding="utf-8", newline="") as handle:
            for row in csv.reader(handle):
                relative, digest = row[0], row[1] if len(row) > 1 else ""
                if relative.startswith("..") or "__pycache__" in relative or not digest:
                    continue
                source = site / relative
                algorithm, _, value = digest.partition("=")
                expected = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).hex()
                if algorithm != "sha256" or sha256(source) != expected:
                    raise SystemExit(f"RECORD-eltérés (módosult csomagfájl): {relative}")
                destination = target / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
                copied.append(relative)
        shutil.copytree(info, target / info.name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__"))
    return copied


def check_tessdata(target: Path) -> None:
    """A nyelvi adatok másolása a profil modell-lenyomatainak ellenőrzésével."""
    profile = json.loads((ROOT / "profiles" / "signal" / "profile.json").read_text(encoding="utf-8"))  # noqa: E501
    pins: dict[str, str] = profile["ocr"]["model_sha256"]
    target.mkdir(parents=True)
    for name in ("hun", "eng", "osd"):
        source = ROOT / "models" / "tessdata" / f"{name}.traineddata"
        digest = sha256(source)
        if name in pins and pins[name] != digest:
            raise SystemExit(f"A(z) {name} nyelvi adat lenyomata eltér a profiltól.")
        shutil.copy2(source, target / source.name)


def publish_app(target: Path) -> None:
    """FCT.exe Release, keretrendszer-függő (hálózat nélkül: NuGet forrás nincs)."""
    env = {**os.environ, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"}
    subprocess.run(["dotnet", "publish", str(ROOT / "src" / "desktop" / "FCT.UI" / "FCT.UI.csproj"),  # noqa: S603, S607
                    "-c", "Release", "-o", str(target), "--self-contained", "false",
                    "-p:DebugType=none", "-warnaserror"], check=True, env=env)


LAUNCHER = r"""@echo off
rem FCT alpha indító: a csomagban levő Python, motor, profilok és nyelvi adatok.
rem Hálózatot nem használ. Előfeltétel: .NET 10 Desktop Runtime, ffprobe, Tesseract.
setlocal
set "FCT_HOME=%~dp0"
set "FCT_PYTHON=%FCT_HOME%python\python.exe"
set "FCT_ENGINE_ROOT=%FCT_HOME%"
set "PYTHONPATH=%FCT_HOME%engine;%FCT_HOME%site"
set "PATH=%FCT_HOME%tools\ffmpeg;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "FCT_PROFILES_DIR=%FCT_HOME%profiles"
set "FCT_ASSETS_DIR=%FCT_HOME%assets"
if not defined FCT_TESSDATA set "FCT_TESSDATA=%FCT_HOME%models\tessdata"
start "" "%FCT_HOME%app\FCT.exe" %*
"""

CHECK_LAUNCHER = r"""@echo off
rem FCT alpha önellenőrzés (offline telepítési teszt, VM-ben is): lenyomatok,
rem környezet, és egy teljes CLI-folyamat a szintetikus mintán.
setlocal
set "FCT_HOME=%~dp0"
set "PYTHONPATH=%FCT_HOME%engine;%FCT_HOME%site"
set "PATH=%FCT_HOME%tools\ffmpeg;%PATH%"
set "PYTHONNOUSERSITE=1"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "FCT_PROFILES_DIR=%FCT_HOME%profiles"
set "FCT_ASSETS_DIR=%FCT_HOME%assets"
if not defined FCT_TESSDATA set "FCT_TESSDATA=%FCT_HOME%models\tessdata"
"%FCT_HOME%python\python.exe" "%FCT_HOME%tools\check_alpha.py" %*
"""


#: Csomag PyAV-val (GPL-3.0); a ``--with-pyav`` állítja.
WITH_PYAV = "--with-pyav" in sys.argv


def main() -> int:
    """Belépési pont."""
    dist = ROOT / "dist"
    target = dist / NAME
    if target.exists():
        raise SystemExit(f"A cél már létezik (nem írjuk felül): {target}")
    print("FCT.exe publikálása (Release) …", file=sys.stderr)
    publish_app(target / "app")
    print("Python értelmező és futásidejű csomagok …", file=sys.stderr)
    copy_python(target / "python")
    if WITH_PYAV:
        print("FIGYELEM: a csomag PyAV-val GPL-3.0 szerint terjeszthető, a források "
              "mellékelésével.", file=sys.stderr)
        RUNTIME_PACKAGES.extend(PYAV_PACKAGES)
    copied = copy_runtime_site(target / "site")
    shutil.copytree(ROOT / "src" / "engine" / "fct_engine", target / "engine" / "fct_engine",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for folder in ("profiles", "assets", "contracts"):
        shutil.copytree(ROOT / folder, target / folder, ignore=shutil.ignore_patterns("__pycache__"))  # noqa: E501
    check_tessdata(target / "models" / "tessdata")
    docs = target / "docs"
    docs.mkdir()
    for name in ("RELEASE.md", "USER_GUIDE.md", "USER_GUIDE.en.md",
                 "THIRD_PARTY.md", "DESKTOP.md", "REVIEW.md",
                 "EXPORT.md", "FORENSIC_POLICY.md", "SECURITY.md"):
        shutil.copy2(ROOT / "docs" / name, docs / name)
    shutil.copytree(ROOT / "docs" / "sbom", docs / "sbom")
    for name in ("README.md", "CHANGELOG.md", "LICENSE", "NOTICE", "components.json"):
        shutil.copy2(ROOT / name, target / name)
    if WITH_PYAV:
        shutil.copy2(ROOT / "licenses" / "GPL-3.0.txt", target / "LICENSE-GPL-3.0.txt")
        shutil.copy2(ROOT / "licenses" / "BINARY-DISTRIBUTION.txt",
                     target / "LICENSE-PACKAGE.txt")
    shutil.copy2(ROOT / "docs" / "COMPONENTS.md", docs / "COMPONENTS.md")
    (target / "tools").mkdir()
    shutil.copy2(ROOT / "scripts" / "check_alpha.py", target / "tools" / "check_alpha.py")
    sample = ROOT / "dist" / "_sample" / "fct-minta-szintetikus.mp4"
    if not sample.is_file():
        subprocess.run([sys.executable, str(ROOT / "tests" / "desktop_fixture.py"),  # noqa: S603
                        "--video-only", str(sample)], check=True, cwd=ROOT)
    (target / "samples").mkdir()
    shutil.copy2(sample, target / "samples" / sample.name)
    (target / "FCT.cmd").write_text(LAUNCHER.replace("\n", "\r\n"), encoding="utf-8")
    (target / "FCT-check.cmd").write_text(CHECK_LAUNCHER.replace("\n", "\r\n"), encoding="utf-8")
    files = sorted(p for p in target.rglob("*") if p.is_file())
    lines = [f"{sha256(p)} *{p.relative_to(target).as_posix()}" for p in files]
    (target / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")
    archive = dist / f"{NAME}.zip"
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(target.rglob("*")):
            if path.is_file():
                zf.write(path, f"{NAME}/{path.relative_to(target).as_posix()}")
    print(json.dumps({"package": str(target), "zip": str(archive), "files": len(files) + 1,
                      "runtime_files_verified": len(copied), "zip_sha256": sha256(archive),
                      "zip_mb": round(archive.stat().st_size / 2**20, 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
