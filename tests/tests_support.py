"""Közös tesztsegédek (szintetikus adat, hamis ffprobe) az FCT tesztekhez.

Cél:
    Mesterséges (szintetikus) tesztadat előállítása és gyakori
    előfeltételek (megnyitott ügy, hamis/valódi ffprobe) biztosítása.

Korlátozások:
    Kizárólag generált adat; valódi ügyadat vagy felvétel nem használható
    (plan.md 4. szakasz). A valódi FFmpeg-et igénylő fixture-ök hiányzó
    eszköz esetén *kihagyják* a tesztet (pytest skip), amit a futás
    összegzése külön jelöl – nem számít sikernek.
"""

from __future__ import annotations

import struct
import subprocess
import zlib
from pathlib import Path

from fct_engine.evidence.probe import Prober, ProbeResult

#: A tesztekben használt vizsgálóazonosító (ékezetes, a Unicode kezelés miatt).
EXAMINER = "tesztelő"


def write_png(path: Path, width: int = 2, height: int = 2, seed: int = 0) -> Path:
    """Érvényes, minimális RGB PNG fájlt ír tisztán Pythonban.

    Args:
        path: A létrehozandó fájl.
        width: Szélesség pixelben.
        height: Magasság pixelben.
        seed: A pixelértékeket eltoló szám; eltérő seed eltérő tartalmat
            (és így eltérő hash-t) ad.

    Returns:
        A megírt fájl útvonala.
    """

    def chunk(kind: bytes, data: bytes) -> bytes:
        """Egy PNG chunk: hossz + típus + adat + CRC."""
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    # Soronként: szűrőbájt (0 = nincs szűrés) + width darab RGB pixel.
    raw = b"".join(
        b"\x00"
        + b"".join(
            bytes(((x + y + seed) % 256, (x * 7) % 256, (y * 13) % 256)) for x in range(width)
        )
        for y in range(height)
    )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_fake_prober(fail_with: Exception | None = None) -> Prober:
    """Hamis metaadat-lekérdezőt ad, amely nem indít külső programot.

    Args:
        fail_with: Ha megadott, ezt a kivételt dobja (pl. sérült fájl szimulálása).

    Returns:
        :data:`Prober` függvény; a kapott útvonalakat a ``calls`` attribútumban gyűjti.
    """
    calls: list[Path] = []

    def probe(path: Path) -> ProbeResult:
        """Rögzíti a hívást és egy rögzített, érvényes eredményt ad."""
        calls.append(path)
        if fail_with is not None:
            raise fail_with
        return ProbeResult(
            raw_json='{"format":{"format_name":"png_pipe"},"streams":[{"codec_type":"video"}]}',
            format_name="png_pipe",
            video_stream_count=1,
        )

    probe.calls = calls  # type: ignore[attr-defined]
    return probe


def make_synthetic_video(ffmpeg_path: str, target: Path, seconds: float = 1.0) -> Path:
    """Szintetikus tesztvideót generál az ffmpeg beépített tesztmintájával.

    Álló (portré) felbontás, mint egy telefon-képernyőfelvétel; a tartalom
    teljesen mesterséges (``testsrc``), ügyadatot nem tartalmaz.

    Args:
        ffmpeg_path: Az ffmpeg futtatható állomány.
        target: A létrehozandó MP4 fájl.
        seconds: Időtartam másodpercben.

    Returns:
        A létrehozott fájl útvonala.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(  # noqa: S603 - rögzített argumentumlista, shell nélkül
        [
            ffmpeg_path, "-v", "error", "-y",
            "-f", "lavfi", "-i", f"testsrc=size=360x640:rate=30:duration={seconds}",
            "-pix_fmt", "yuv420p", str(target),
        ],
        check=True,
        timeout=120,
    )
    return target
