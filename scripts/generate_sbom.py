"""Függőségi licencjegyzék és SBOM előállítása (M8, plan.md 8. szakasz).

Cél:
    „Függőségi licenc/SBOM, modellhash és offline csomag ellenőrzése kiadás
    előtt.” A telepített Python csomagok metaadataiból (hálózat nélkül), a
    külső eszközök felmért verzióiból és a modell-lenyomatokból:

    - ``docs/sbom/fct-sbom.cdx.json`` – CycloneDX 1.5 (JSON) SBOM;
    - ``docs/THIRD_PARTY.md`` – emberi olvasásra szánt licencjegyzék, a
      terjesztés szempontjából figyelmet igénylő tételek kiemelésével.

Használat (a repository gyökeréből)::

    .venv/Scripts/python.exe scripts/generate_sbom.py

Korlátozások:
    - A licencadat a csomag saját metaadata (License-Expression, License,
      osztályozók); ez nem jogi vélemény. A „figyelmet igényel” jelölésű
      tételeket kiadás előtt emberi (jogi) felülvizsgálat dönti el.
    - Hálózatot nem használ; a külső programok verzióját helyben kérdezi le.
"""

from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import re
import shutil
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src" / "engine"))

from fct_engine import __version__  # noqa: E402

#: Futásidejű közvetlen függőségek (src/engine/pyproject.toml).
RUNTIME = {"av", "numpy", "opencv-python-headless"}

#: A bináris csomagba kerülő, nem pip-csomagként nyilvántartott komponensek
#: (név, verzió, licenc, megjegyzés). A PyAV könyvtárainak verziói a pyav-ffmpeg
#: 9.0.2-1 build rögzített forráslistájából valók; a PyAV vagy az OpenCV frissítésekor
#: ezt a listát is frissíteni kell.
_PYAV = "a PyAV av.libs mappájában vagy az FFmpeg-DLL-ekbe építve"
BUNDLED = [
    ("CPython értelmező és standard könyvtár (python/)", "3.13", "PSF-2.0",
     "licencszöveg: python/LICENSE.txt"),
    ("FFmpeg az OpenCV-ben (opencv_videoio_ffmpeg DLL)", "9.0.2", "LGPL-2.1-or-later",
     "licencszöveg: site/cv2/LICENSE-3RD-PARTY.txt; benne libvpx, aom, OpenH264-illesztés"),
    ("OpenBLAS és GCC futtatókönyvtárak (numpy.libs)", "a numpy kerékcsomag szerint",
     "BSD-3-Clause; GPL-3.0 with GCC exception",
     "licencszöveg: site/numpy-*.dist-info/licenses/"),
    ("x264", "b35605ac", "GPL-2.0-or-later", _PYAV),
    ("x265", "4.3", "GPL-2.0-or-later", _PYAV),
    ("LAME (bwlame)", "3.101.0", "LGPL-2.0-or-later", _PYAV),
    ("libiconv", "1.19", "LGPL-2.1-or-later", _PYAV),
    ("dav1d", "1.5.4", "BSD-2-Clause", _PYAV),
    ("SVT-AV1", "4.2.0", "BSD-3-Clause-Clear", _PYAV),
    ("libvpx", "1.17.0", "BSD-3-Clause", _PYAV),
    ("libwebp", "1.6.0", "BSD-3-Clause", _PYAV),
    ("libvmaf", "3.2.1", "BSD-2-Clause-Patent", _PYAV),
    ("Opus", "1.6.1", "BSD-3-Clause", _PYAV),
    ("libpng", "1.6.58", "libpng-2.0", _PYAV),
    ("libvpl", "2.16.0", "MIT", _PYAV),
    ("zlib", "MSYS2", "Zlib", _PYAV),
    ("libgcc, libstdc++, winpthread", "MSYS2",
     "GPL-3.0 with GCC exception; MIT", _PYAV),
]

#: Fejlesztői közvetlen függőségek.
DEV = {"pillow", "pytest", "ruff", "mypy"}


def _norm(name: str) -> str:
    """PEP 503 normalizált név."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _license(dist: md.Distribution) -> str:
    """A csomag licence a metaadatból (kifejezés, mező vagy osztályozó)."""
    meta = dist.metadata
    expression = meta.get("License-Expression")
    if expression:
        return str(expression)
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]
    field = (meta.get("License") or "").strip()
    if classifiers:
        return " / ".join(classifiers)
    return field.splitlines()[0][:80] if field else "ismeretlen"


def _closure(roots: set[str]) -> set[str]:
    """A közvetlen függőségek tranzitív lezárása a telepített csomagok közt."""
    installed = {_norm(d.metadata["Name"]): d for d in md.distributions()}
    seen: set[str] = set()
    stack = [_norm(r) for r in roots]
    while stack:
        name = stack.pop()
        if name in seen or name not in installed:
            continue
        seen.add(name)
        for requirement in installed[name].requires or []:
            if "extra ==" in requirement:
                continue
            match = re.match(r"[A-Za-z0-9_.\-]+", requirement)
            if match:
                stack.append(_norm(match.group(0)))
    return seen


def _tool_version(command: list[str]) -> str | None:
    """Külső program verziójának első sora (helyben, hálózat nélkül)."""
    exe = shutil.which(command[0])
    if exe is None:
        return None
    try:
        out = subprocess.run([exe, *command[1:]], capture_output=True, text=True,  # noqa: S603
                             timeout=20, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else None  # noqa: E501


def _pyav_ffmpeg() -> dict[str, str]:
    """A PyAV-ba épített FFmpeg verziója és saját licencbevallása."""
    try:
        from av import _core
    except ImportError:
        return {}
    meta = _core.library_meta["libavcodec"]
    config = str(meta.get("configuration", ""))
    gpl_libs = [t for t in config.split() if t in ("--enable-libx264", "--enable-libx265",
                                                     "--enable-gpl", "--enable-nonfree")]
    return {"version": str(_core.ffmpeg_version_info), "license": str(meta.get("license")),
            "gpl_related_flags": " ".join(gpl_libs)}


def main() -> int:
    """Belépési pont."""
    installed = {_norm(d.metadata["Name"]): d for d in md.distributions()}
    runtime = _closure(RUNTIME)
    dev = _closure(DEV) - runtime
    components: list[dict[str, object]] = []
    rows: list[tuple[str, str, str, str]] = []
    for scope, names in (("runtime", runtime), ("dev", dev)):
        for name in sorted(names):
            dist = installed[name]
            version = dist.version
            licence = _license(dist)
            components.append({
                "type": "library", "name": dist.metadata["Name"], "version": version,
                "purl": f"pkg:pypi/{name}@{version}",
                "licenses": [{"license": {"name": licence}}],
                "scope": "required" if scope == "runtime" else "excluded",
                "properties": [{"name": "fct:scope", "value": scope}]})
            rows.append((scope, dist.metadata["Name"], version, licence))
    ffav = _pyav_ffmpeg()
    tools = [
        ("ffprobe / ffmpeg (külső program)", _tool_version(["ffprobe", "-version"]) or "nem található",  # noqa: E501
         "GPL-3.0 (a gyan.dev „essentials” build)", "FIGYELMET IGÉNYEL: terjesztéshez LGPL build vagy jogi döntés"),  # noqa: E501
        *BUNDLED,
        ("FFmpeg a PyAV-ban (beépített)", ffav.get("version", "?"),
         f"saját bevallás: {ffav.get('license', '?')}",
         f"GPL-es könyvtárakkal épült ({ffav.get('gpl_related_flags')}); a PyAV-os csomag egésze GPL-3.0 (licenses/)"),  # noqa: E501
        ("Tesseract OCR (külső program)", "5.5.3", "Apache-2.0", "–"),
        ("Tesseract nyelvi adatok (hun, eng, osd; tessdata_fast)", "lásd docs/DEPENDENCIES.md",
         "Apache-2.0", "modell-lenyomatok a profilban rögzítve"),
        (".NET 10 Desktop Runtime (FCT.exe futtatása)", "10.0.x", "MIT", "keretrendszer-függő FCT.exe; NuGet csomag nincs"),  # noqa: E501
        ("PaddleOCR / PaddlePaddle (opcionális, külön környezet)", "3.7.0 / 3.3.1", "Apache-2.0",
         "csak összehasonlító motor; nem része az alpha csomagnak"),
        ("FCT arculati csomag (assets/)", "jóváhagyott",
         "saját készítésű, AI-val generált; az Apache-2.0-tól elkülönítve",
         "változatlan, SHA256SUMS szerint ellenőrzött"),
        # M10: opcionális AI – külső, a felhasználó által telepített futtató és
        # modell; egyik sem része a csomagnak, az FCT nem tölti le (ADR 0004).
        ("Ollama (opcionális, külső program; M10)", "0.40.17", "MIT",
         "nem része a csomagnak; csak loopback címen érjük el (ADR 0004)"),
        ("MiniCPM-OCR 1.0 GGUF modell (opcionális; M10)", "Q4_K_M, lenyomat `1e5957df…`",
         "Apache-2.0 (OpenBMB)", "nem része a csomagnak; az FCT nem tölti le"),
    ]
    for name, version, licence, note in tools:
        components.append({"type": "application", "name": name, "version": version,
                           "licenses": [{"license": {"name": licence}}],
                           "properties": [{"name": "fct:note", "value": note}]})
    sbom = {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {"timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                     "component": {"type": "application", "name": "FCT – Forensic Chat Transcriber",
                                   "version": __version__},
                     "tools": [{"name": "scripts/generate_sbom.py"}]},
        "components": components,
    }
    out_dir = ROOT / "docs" / "sbom"
    out_dir.mkdir(parents=True, exist_ok=True)
    sbom_path = out_dir / "fct-sbom.cdx.json"
    sbom_path.write_text(json.dumps(sbom, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = [
        "# Harmadik féltől származó komponensek és licencek", "",
        f"Előállítva: {datetime.now(UTC).strftime('%Y-%m-%d')} · `scripts/generate_sbom.py` · "
        f"fct_engine {__version__} · SBOM: [sbom/fct-sbom.cdx.json](sbom/fct-sbom.cdx.json) "
        f"(SHA-256 `{hashlib.sha256(sbom_path.read_bytes()).hexdigest()[:16]}…`)", "",
        "> A licencadat a komponensek saját metaadata; ez nem jogi vélemény. A „FIGYELMET IGÉNYEL” "
        "tételekről terjesztés előtt emberi (jogi) döntés szükséges.", "",
        "## Külső programok, modellek, keretrendszer", "",
        "| Komponens | Verzió | Licenc | Megjegyzés |", "| --- | --- | --- | --- |",
        *[f"| {n} | {v} | {licence} | {note} |" for n, v, licence, note in tools], "",
        "## Python csomagok", "",
        "| Hatókör | Csomag | Verzió | Licenc (metaadat) |", "| --- | --- | --- | --- |",
        *[f"| {s} | {n} | {v} | {licence} |" for s, n, v, licence in rows], "",
        "`runtime`: a motor futásához szükséges (tranzitívan); `dev`: csak fejlesztéshez/teszthez, "
        "nem része a terjesztésnek.", "",
    ]
    (ROOT / "docs" / "THIRD_PARTY.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"SBOM: {sbom_path} ({len(components)} komponens)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
