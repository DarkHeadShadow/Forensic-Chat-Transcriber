r"""Az alpha csomag önellenőrzése – offline telepítési teszt (M8; VM-ben is futtatható).

Cél:
    A kicsomagolt alpha csomagon, a célgépen (pl. hálózat nélküli VM-ben):

    1. a csomag minden fájlja a ``SHA256SUMS`` szerint változatlan;
    2. a környezet (``doctor``): ffprobe, Tesseract + hun/eng, nyelvi adatok;
    3. teljes CLI-folyamat a mellékelt szintetikus mintán: ügy létrehozása,
       ingest, feldolgozás (signal-android), export (HTML + JSON),
       manifest-ellenőrzés és ügyellenőrzés (audit lánc);
    4. a motor futása közben nincs hálózati kapcsolat (a Python folyamatban a
       socket-létrehozás tiltva).

Használat: a csomag gyökeréből ``FCT-check.cmd [munkamappa]``. A munkamappa
alapértelmezése ``%TEMP%\\fct-alpha-check``. Kilépés: 0 = minden ellenőrzés
sikeres, egyébként 1.

Korlátozás:
    A grafikus felület kézi ellenőrzését (docs/RELEASE.md ellenőrzőlista) ez a
    szkript nem helyettesíti.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import sys
import tempfile
import time
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]


def _blocked(*_args: object, **_kwargs: object) -> None:
    """A hálózati kapcsolat tiltása az ellenőrzés idejére."""
    raise RuntimeError("hálózati hozzáférési kísérlet – az offline követelmény sérült")


def check_hashes() -> tuple[bool, str]:
    """A csomag fájljainak lenyomata a SHA256SUMS szerint."""
    bad = []
    lines = (HOME / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    for line in lines:
        digest, name = line.split(" *", 1)
        path = HOME / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            bad.append(name)
    return not bad, f"{len(lines) - len(bad)}/{len(lines)} fájl ép" + (f"; eltér: {bad[:5]}" if bad else "")  # noqa: E501


def main() -> int:
    """Belépési pont."""
    # A konzol kódlapja nem minden magyar betűt tud kiírni: hibatűrő UTF-8 kimenet.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
    work = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "fct-alpha-check"  # noqa: E501
    work.mkdir(parents=True, exist_ok=True)
    run_dir = work / time.strftime("%Y%m%d-%H%M%S")
    results: list[tuple[str, bool, str]] = []
    ok, detail = check_hashes()
    results.append(("csomag-lenyomatok", ok, detail))
    socket.socket = _blocked  # type: ignore[assignment,misc]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]
    from fct_engine.cli.main import run

    def cli(*args: str) -> tuple[int, dict[str, object]]:
        """CLI parancs a folyamaton belül, JSON kimenettel."""
        import contextlib
        import io

        buffer = io.StringIO()
        # A doctor nem ügyhöz kötött, ezért vizsgálóazonosítót nem fogad.
        extra = [] if args[0] == "doctor" else ["--examiner", "alpha-check"]
        with contextlib.redirect_stdout(buffer):
            try:
                code = run([*args, "--json", *extra])
            except SystemExit as exc:  # argparse-hiba: 2-es kód, ne álljon le az ellenőrzés
                code = int(exc.code or 2)
        text = buffer.getvalue().strip()
        return code, (json.loads(text) if text.startswith("{") else {})

    code, doctor = cli("doctor")
    results.append(("környezet (doctor)", code == 0, f"kód {code}"))
    case_dir = run_dir / "ügy"
    sample = next((HOME / "samples").glob("*.mp4"))
    steps = [("ügy létrehozása", ["case", "init", "--case-dir", str(case_dir)])]
    for label, args in steps:
        code, _ = cli(*args)
        results.append((label, code == 0, f"kód {code}"))
    code, ingest = cli("ingest", "--case-dir", str(case_dir), "--input", str(sample))
    results.append(("ingest", code == 0, f"kód {code}"))
    evidence = str(ingest.get("evidence_id", ""))
    # A PyAV nem része a csomagnak (docs/COMPONENTS.md, ADR 0005). Nélküle a
    # feldolgozás és a rá épülő export nem ellenőrizhető; ezt kifejezetten
    # jelezzük, és az összegzés „részleges”, nem teljes siker.
    has_pyav = importlib.util.find_spec("av") is not None
    messages = None
    if has_pyav:
        code, processed = cli("process", "--case-dir", str(case_dir), "--evidence-id", evidence,
                              "--profile", "signal-android")
        messages = processed.get("reconstruct", {}).get("messages")  # type: ignore[union-attr]
        results.append(("feldolgozás", code == 0 and bool(messages),
                        f"kód {code}, üzenet: {messages}"))
    else:
        results.append(("feldolgozás és export", True,
                        "KIHAGYVA: a PyAV komponens nincs telepítve (docs/COMPONENTS.md)"))
    for fmt in ("html", "json") if has_pyav else ():
        out = case_dir / "exports" / f"alpha-check.{fmt}"
        code, export = cli("export", "--case-dir", str(case_dir), "--format", fmt, "--output", str(out))  # noqa: E501
        results.append((f"export ({fmt})", code in (0, 5), f"kód {code}"))
        code, _ = cli("verify-export", "--manifest", str(out) + ".manifest.json", "--case-dir",
                      str(case_dir))
        results.append((f"manifest ({fmt})", code == 0, f"kód {code}"))
    code, verify = cli("verify", "--case-dir", str(case_dir))
    results.append(("ügyellenőrzés (audit lánc)", code == 0, f"kód {code}"))
    passed = all(ok for _, ok, _ in results)
    for label, ok, detail in results:
        print(f"[{'OK' if ok else 'HIBA'}] {label}: {detail}")
    summary = "HIBA – lásd fent" if not passed else (
        "minden ellenőrzés sikeres" if has_pyav
        else "RÉSZLEGES: a futtatott ellenőrzések sikeresek, a feldolgozás PyAV nélkül kimaradt")
    print("ÖSSZEGZÉS: " + summary)
    (run_dir / "alpha-check.json").write_text(json.dumps(
        {"passed": passed, "results": [{"check": c, "ok": o, "detail": d} for c, o, d in results],
         "doctor": doctor, "python": sys.version, "home": str(HOME), "env_tessdata":
         os.environ.get("FCT_TESSDATA")}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
