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

import numpy as np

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


# =============================================================================
# Szintetikus chat-görgetési videó (M2)
# =============================================================================

#: A szintetikus „telefonképernyő” (viewport) mérete: szélesség, magasság.
VIEWPORT = (360, 640)


def make_chat_canvas(height: int = 4000, seed: int = 0, dark: bool = False) -> np.ndarray:
    """Mesterséges chat-felületet rajzol: váltakozó oldalú, szöveges buborékok.

    A szöveg kizárólag generált ("Uzenet 12 ...") – nem valódi chat. A
    buborékok helyzete a seed-ből determinisztikus, így a tesztek
    reprodukálhatók.

    Args:
        height: A teljes (görgethető) vászon magassága pixelben.
        seed: Véletlenmag a buborékok elrendezéséhez.
        dark: Sötét téma (vágás-teszthez: jól elkülönülő második felület).

    Returns:
        ``height × 360 × 3`` BGR kép.
    """
    import cv2

    rng = np.random.default_rng(seed)
    width = VIEWPORT[0]
    background = (24, 24, 24) if dark else (255, 255, 255)
    canvas = np.full((height, width, 3), background, dtype=np.uint8)
    words = ["lorem", "ipsum", "dolor", "sit", "amet", "foto", "holnap", "ok", "rendben",
             "koszi", "talalkozo", "ora", "perc", "uzenet"]
    y = 16
    index = 0
    while y < height - 80:
        lines = int(rng.integers(1, 4))
        texts = [
            f"Uzenet {index} " + " ".join(rng.choice(words, size=int(rng.integers(2, 4))))
            for _ in range(lines)
        ]
        bubble_h = 14 + 22 * lines
        bubble_w = int(rng.integers(170, 300))
        outgoing = bool(index % 2)
        x = width - bubble_w - 10 if outgoing else 10
        fill = (235, 200, 120) if outgoing else ((70, 70, 70) if dark else (232, 232, 232))
        cv2.rectangle(canvas, (x, y), (x + bubble_w, y + bubble_h), fill, thickness=-1)
        ink = (255, 255, 255) if dark else (20, 20, 20)
        for i, text in enumerate(texts):
            cv2.putText(canvas, text, (x + 8, y + 24 + 22 * i), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, ink, 1, cv2.LINE_AA)
        y += bubble_h + 14
        index += 1
    return canvas


def render_frames_to_video(
    ffmpeg_path: str, frames: list[np.ndarray], target: Path, fps: int = 30,
    extra_args: list[str] | None = None,
) -> Path:
    """Képkockák sorozatából videót kódol (stdin-en nyers BGR, ffmpeg libx264).

    Args:
        ffmpeg_path: Az ffmpeg futtatható állomány.
        frames: Azonos méretű BGR képkockák.
        target: A kimeneti fájl (.mp4 vagy .mkv).
        fps: Képkocka/másodperc (CFR).
        extra_args: További kimeneti ffmpeg argumentumok (pl. VFR szűrő).

    Returns:
        A létrehozott fájl.
    """
    height, width = frames[0].shape[:2]
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg_path, "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", str(fps),
        "-i", "-",
        *(extra_args or []),
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt", "yuv420p",
        "-g", str(fps), str(target),
    ]
    data = b"".join(frame.tobytes() for frame in frames)
    subprocess.run(command, input=data, check=True, timeout=300)  # noqa: S603
    return target


def scroll_frames(
    canvas: np.ndarray, offsets: list[int], blur_sigma: dict[int, float] | None = None
) -> list[np.ndarray]:
    """A vászonból viewport-kivágásokat készít a megadott görgetési pozíciókban.

    Args:
        canvas: A teljes chatvászon.
        offsets: Képkockánkénti függőleges pozíció (a viewport teteje).
        blur_sigma: Képkockaindex → Gauss-elmosás szigmája (homály szimulálása).

    Returns:
        A képkockák listája.
    """
    import cv2

    height = VIEWPORT[1]
    frames = []
    for i, offset in enumerate(offsets):
        frame = canvas[offset : offset + height].copy()
        sigma = (blur_sigma or {}).get(i)
        if sigma:
            frame = cv2.GaussianBlur(frame, (0, 0), sigma)
        frames.append(frame)
    return frames


def ramp(start: int, stop: int, count: int) -> list[int]:
    """Egyenletes görgetés: ``count`` darab pozíció ``start``-tól ``stop``-ig."""
    if count <= 1:
        return [stop]
    return [round(start + (stop - start) * i / (count - 1)) for i in range(count)]
