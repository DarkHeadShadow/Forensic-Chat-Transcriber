"""Médiametaadat-lekérdezés ffprobe-bal.

Cél:
    Az import során a forrásfájl technikai metaadatainak (konténer, streamek,
    időtartam, forgatás) rögzítése az ffprobe nyers JSON kimenetéből
    (plan.md 5. szakasz: ffprobe JSON), és a nem dekódolható (sérült vagy
    nem média) fájlok kiszűrése.

Felelősség:
    Az ffprobe indítása biztonságos módon, a kimenet kanonikus JSON-ná
    alakítása, alapvető érvényességi ellenőrzés (van-e képi stream).

Korlátozások (plan.md 8. szakasz):
    - Shell nélkül, argumentumlistával, időkorláttal.
    - Csak helyi fájl: a bemenet ``file:`` előtagot kap, és a
      ``-protocol_whitelist file`` minden más protokollt (http, rtmp, ...)
      letilt, így egy rosszindulatú konténer sem nyithat hálózati kapcsolatot.
    - Az ffprobe kimenetét nem módosítjuk tartalmilag, csak kanonikus
      formára (rendezett kulcsok) hozzuk a reprodukálható tároláshoz.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fct_engine.errors import InputError, ProcessingError
from fct_engine.external_tools import Locator, make_locator
from fct_engine.storage.audit import canonical_json

#: A bizonyíték fajtája: videó vagy állókép.
MediaKind = Literal["video", "image"]

#: Az MVP-ben támogatott kiterjesztések (plan.md 2. szakasz: MP4/MOV/MKV és
#: PNG/JPG). A kiterjesztés csak előszűrés; a tényleges tartalmat az ffprobe
#: ellenőrzi.
SUPPORTED_EXTENSIONS: Mapping[str, MediaKind] = {
    ".mp4": "video",
    ".mov": "video",
    ".mkv": "video",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
}

#: Az ffprobe futásidejének felső korlátja másodpercben. A metaadat-olvasás
#: normál esetben másodpercek alatt kész; a korlát a szándékosan
#: lassító/rosszindulatú fájlok ellen véd.
PROBE_TIMEOUT_S = 120.0


@dataclass(frozen=True)
class ProbeResult:
    """Az ffprobe eredménye.

    Attributes:
        raw_json: Az ffprobe kimenete kanonikus JSON-ként (tárolásra).
        format_name: A konténer formátumneve (pl. ``"mov,mp4,m4a,3gp,3g2,mj2"``).
        video_stream_count: A képi streamek száma (állóképnél is ≥ 1).
    """

    raw_json: str
    format_name: str | None
    video_stream_count: int


#: Típusálnév: fájlból metaadatot előállító függvény (dependency injection).
Prober = Callable[[Path], ProbeResult]


def parse_probe_output(text: str) -> ProbeResult:
    """Feldolgozza és érvényesíti az ffprobe JSON kimenetét.

    Args:
        text: Az ffprobe ``-print_format json`` kimenete.

    Returns:
        A feldolgozott eredmény.

    Raises:
        InputError: Érvénytelen JSON, vagy nincs egyetlen képi stream sem
            (pl. csak hangot tartalmazó fájl).
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError("probe_invalid_output", "Az ffprobe kimenete nem értelmezhető.") from exc
    if not isinstance(data, dict):
        raise InputError("probe_invalid_output", "Az ffprobe kimenete nem értelmezhető.")
    streams = data.get("streams") or []
    video_count = sum(
        1 for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"
    )
    if video_count == 0:
        raise InputError(
            "media_no_video_stream", "A fájl nem tartalmaz megjeleníthető képi adatot."
        )
    fmt = data.get("format")
    format_name = fmt.get("format_name") if isinstance(fmt, dict) else None
    return ProbeResult(
        raw_json=canonical_json(data),
        format_name=str(format_name) if format_name is not None else None,
        video_stream_count=video_count,
    )


def make_ffprobe_prober(ffprobe_path: str, timeout_s: float = PROBE_TIMEOUT_S) -> Prober:
    """Létrehoz egy ffprobe-alapú metaadat-lekérdezőt.

    Args:
        ffprobe_path: Az ffprobe futtatható állomány útvonala.
        timeout_s: Időkorlát másodpercben.

    Returns:
        :data:`Prober` függvény.
    """

    def probe(path: Path) -> ProbeResult:
        """Lefuttatja az ffprobe-ot a megadott helyi fájlon."""
        command = [
            ffprobe_path,
            "-v", "error",
            "-hide_banner",
            # Kizárólag helyi fájl olvasható (hálózati protokollok tiltva).
            "-protocol_whitelist", "file",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            # A 'file:' előtag megakadályozza, hogy egy különleges fájlnév
            # (pl. 'http:...' vagy '-' kezdetű) protokollként/opcióként
            # értelmeződjön.
            "file:" + str(path.absolute()),
        ]
        try:
            completed = subprocess.run(  # noqa: S603 - rögzített argumentumlista, shell nélkül
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise InputError(
                "probe_timeout", "Az ffprobe időtúllépéssel leállt.", {"timeout_s": timeout_s}
            ) from exc
        except OSError as exc:
            raise ProcessingError(
                "ffprobe_start_failed", "Az ffprobe nem indítható.", {"error": str(exc)}
            ) from exc
        if completed.returncode != 0:
            # Nem nulla kód: a fájl nem dekódolható (sérült / nem média).
            # Csak az első diagnosztikai sort adjuk tovább.
            first = (completed.stderr or "").strip().splitlines()
            raise InputError(
                "media_unreadable",
                "A médiafájl nem olvasható (sérült vagy nem támogatott).",
                {"ffprobe_error": first[-1] if first else None},
            )
        return parse_probe_output(completed.stdout)

    return probe


def default_prober(locator: Locator | None = None) -> Prober:
    """Visszaadja a rendszeren elérhető ffprobe-ra épülő lekérdezőt.

    Args:
        locator: Programkereső; ``None`` esetén az alapértelmezett.

    Returns:
        :data:`Prober` függvény.

    Raises:
        ProcessingError: Ha az ffprobe nem található.
    """
    path = (locator or make_locator())("ffprobe")
    if path is None:
        raise ProcessingError(
            "ffprobe_missing",
            "Az ffprobe nem található (PATH vagy FCT_FFPROBE). "
            "Futtasd: python -m fct_engine doctor",
        )
    return make_ffprobe_prober(path)
