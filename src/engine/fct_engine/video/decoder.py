"""Időbélyeg-helyes, streamelt videódekódolás PyAV-vel.

Cél:
    A plan.md 6.1 szakasza: stream-választás, PTS-helyes dekódolás,
    forgatási metaadat és változó képkockasebesség (VFR) kezelése, a hibás
    szakaszok elhallgatása nélkül.

Felelősség:
    - A bizonyíték-munkapéldány megnyitása **Python fájlobjektumon át**: így
      az FFmpeg semmilyen protokollt (http, rtmp, concat, …) nem használhat,
      csak a már megnyitott helyi fájl bájtjait olvassa (plan.md 8. szakasz).
    - Képkockánként: dekódolási sorszám, nyers PTS, time_base, ebből pontos
      (törtaritmetikás) videópozíció, orientált BGR kép.
    - Hibák rögzítése: sérült csomag, sérült képkocka, korai streamvég.

Korlátozások:
    - Hiányzó PTS-nél a pozíció ``None``; nem számolunk sorszám × FPS
      alapján hamis pontosságú időt (plan.md 5. szakasz).
    - VFR felvételnél a PTS-ugrás normális (Android képernyőfelvétel álló
      képnél nem ír képkockát), ezért önmagában nem hiba.
    - Csak 90 fok többszörösével forgatott felvétel támogatott; más szög
      bemeneti hiba (ferde kijelzőfotó korrekciója külön modul lesz).
    - A dekóder egyszerre egy képkockát ad ki; a hívó nem tarthatja meg
      a képeket, így a memóriaigény független a videó hosszától.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from types import TracebackType
from typing import BinaryIO

import av
import av.container
import av.error
import av.video.stream
import numpy as np

from fct_engine.errors import InputError
from fct_engine.selection.metrics import BgrImage

#: Mikroszekundum / másodperc.
US_PER_SECOND = 1_000_000


@dataclass(frozen=True)
class StreamInfo:
    """A kiválasztott videóstream adatai.

    Attributes:
        stream_index: A stream sorszáma a konténerben.
        codec: A kodek neve.
        coded_width: A kódolt (forgatás előtti) szélesség.
        coded_height: A kódolt (forgatás előtti) magasság.
        time_base: A stream időalapja (PTS egység másodpercben).
        declared_end_us: A konténer szerinti vége (kezdet + időtartam)
            mikroszekundumban, vagy ``None``, ha nincs megadva.
    """

    stream_index: int
    codec: str
    coded_width: int
    coded_height: int
    time_base: Fraction | None
    declared_end_us: int | None


@dataclass(frozen=True)
class DecodedFrame:
    """Egy dekódolt, orientált képkocka.

    Attributes:
        decode_index: 0-tól induló sorszám a dekóder kimenetén (megjelenítési
            sorrend); a mentett képkocka ezzel és a PTS-sel azonosítható újra.
        pts: Nyers PTS a stream időalapjában, vagy ``None``.
        time_base: Az időalap, vagy ``None``.
        position_us: ``pts × time_base`` mikroszekundumban (kerekítve), vagy ``None``.
        rotation_deg: A megjelenítési forgatás az óramutatóval ellentétes
            irányban (0/90/180/270); a kép már ennek megfelelően orientált.
        corrupt: A dekóder sérültnek jelölte (hibaelrejtéssel készült).
        image: Az orientált BGR kép (H×W×3, uint8).
    """

    decode_index: int
    pts: int | None
    time_base: Fraction | None
    position_us: int | None
    rotation_deg: int
    corrupt: bool
    image: BgrImage = field(repr=False)

    @property
    def width(self) -> int:
        """Az orientált kép szélessége."""
        return int(self.image.shape[1])

    @property
    def height(self) -> int:
        """Az orientált kép magassága."""
        return int(self.image.shape[0])


@dataclass(frozen=True)
class DecodeIssue:
    """Dekódolás közben észlelt probléma.

    Attributes:
        kind: ``decode_error`` (sérült csomag) vagy ``demux_error``
            (a konténer olvasása megszakadt).
        after_decode_index: Az utolsó sikeresen dekódolt képkocka sorszáma,
            vagy ``None``, ha még nem volt ilyen.
        message: A könyvtár rövid hibaüzenete (ügytartalmat nem tartalmaz).
    """

    kind: str
    after_decode_index: int | None
    message: str


def position_us(pts: int | None, time_base: Fraction | None) -> int | None:
    """PTS-ből mikroszekundumos pozíciót számol pontos törtaritmetikával.

    Lebegőpontos számítás nagy PTS-nél kerekítési hibát okozhatna; a
    ``Fraction`` pontos, csak a végén kerekítünk (bankár-kerekítés nélkül,
    a ``round`` Python 3 szabálya szerint).

    Args:
        pts: Nyers PTS vagy ``None``.
        time_base: Időalap vagy ``None``.

    Returns:
        Mikroszekundum, vagy ``None``, ha bármelyik bemenet hiányzik.
    """
    if pts is None or time_base is None:
        return None
    return round(Fraction(pts) * time_base * US_PER_SECOND)


def to_fraction(value: object) -> Fraction | None:
    """A PyAV időalapját (``Fraction`` vagy ``AVRational``) ``Fraction``-né alakítja.

    A PyAV típusleírása ``AVRational``-t jelez, futásidőben ``Fraction``
    érkezik; a számláló/nevező alapú átalakítás mindkettőre pontos.

    Args:
        value: Időalap vagy ``None``.

    Returns:
        Pontos tört, vagy ``None``, ha nincs (vagy 0 nevezőjű) időalap.
    """
    if value is None:
        return None
    numerator = getattr(value, "numerator", None)
    denominator = getattr(value, "denominator", None)
    if not isinstance(numerator, int) or not isinstance(denominator, int) or denominator == 0:
        return None
    return Fraction(numerator, denominator)


def orient(image: BgrImage, rotation_deg: int) -> BgrImage:
    """A megjelenítési forgatásnak megfelelően orientálja a képet.

    A PyAV ``frame.rotation`` értéke az óramutatóval ellentétes szög; az
    ``np.rot90`` szintén ebbe az irányba forgat. Ezt a párosítást az FFmpeg
    saját automatikus forgatásával pixelpontosan ellenőriztük (90, −90, 180
    fok; lásd tests/integration/test_m2_frames.py).

    Args:
        image: A kódolt (nyers) kép.
        rotation_deg: Forgatási szög; 90 többszörösének kell lennie.

    Returns:
        Az orientált kép, összefüggő memóriában.

    Raises:
        InputError: Ha a szög nem 90 többszöröse.
    """
    if rotation_deg % 90 != 0:
        raise InputError(
            "unsupported_rotation",
            "Csak 90 fok többszörösével forgatott videó támogatott.",
            {"rotation_deg": rotation_deg},
        )
    k = (rotation_deg // 90) % 4
    if k == 0:
        return image
    return np.ascontiguousarray(np.rot90(image, k=k))


class VideoDecoder:
    """Streamelt videódekóder egy bizonyítékfájlhoz.

    Kontextuskezelőként használandó; a :meth:`frames` generátor egyszer
    járható be.

    Attributes:
        info: A kiválasztott stream adatai.
        issues: A dekódolás közben észlelt problémák.
    """

    def __init__(self, path: Path, stream_index: int | None = None) -> None:
        """Megnyitja a fájlt és kiválasztja a videóstreamet.

        Args:
            path: A (csak olvasható) munkapéldány útvonala.
            stream_index: Kifejezetten választott stream; ``None`` esetén a
                legnagyobb felbontású videóstream (egyezésnél a kisebb sorszám).

        Raises:
            InputError: A fájl nem nyitható meg médiaként, nincs videóstream,
                vagy a megadott stream nem videó.
        """
        self._handle: BinaryIO = path.open("rb")
        try:
            self._container: av.container.InputContainer = av.open(self._handle, mode="r")
        except av.error.FFmpegError as exc:
            self._handle.close()
            raise InputError(
                "media_unreadable", "A videó nem nyitható meg.", {"error": type(exc).__name__}
            ) from exc
        self._stream = self._choose_stream(stream_index)
        self.issues: list[DecodeIssue] = []
        self.info = self._describe()

    def _choose_stream(self, stream_index: int | None) -> av.video.stream.VideoStream:
        """Kiválasztja a feldolgozandó videóstreamet (lásd :meth:`__init__`)."""
        videos = list(self._container.streams.video)
        if stream_index is not None:
            for stream in videos:
                if stream.index == stream_index:
                    return stream
            self.close()
            raise InputError(
                "stream_not_video", "A megadott stream nem videó.", {"stream_index": stream_index}
            )
        if not videos:
            self.close()
            raise InputError("media_no_video_stream", "A fájlban nincs videóstream.")
        # Egy képernyőfelvételben jellemzően egy videóstream van; több esetén
        # (pl. beágyazott bélyegkép) a legnagyobb felbontású a tényleges tartalom.
        return max(videos, key=lambda s: (s.codec_context.width * s.codec_context.height, -s.index))

    def _describe(self) -> StreamInfo:
        """Összeállítja a stream leírását, a konténer szerinti véggel."""
        stream = self._stream
        container = self._container
        declared_end: int | None = None
        # A konténer időtartama és kezdete AV_TIME_BASE (mikroszekundum) egységben.
        if container.duration is not None:
            declared_end = int(container.duration) + int(container.start_time or 0)
        return StreamInfo(
            stream_index=stream.index,
            codec=stream.codec_context.name,
            coded_width=stream.codec_context.width,
            coded_height=stream.codec_context.height,
            time_base=to_fraction(stream.time_base),
            declared_end_us=declared_end,
        )

    def frames(self) -> Iterator[DecodedFrame]:
        """Bejárja a képkockákat megjelenítési sorrendben.

        A csomagokat egyenként demuxoljuk és dekódoljuk, így egy sérült
        csomag után a dekódolás folytatódik; a hibát az :attr:`issues`
        lista rögzíti, a hívó gapként jelölheti.

        Yields:
            Az egymást követő dekódolt képkockák.
        """
        decode_index = 0
        last_good: int | None = None
        packets = self._container.demux(self._stream)
        while True:
            try:
                packet = next(packets)
            except StopIteration:
                break
            except av.error.FFmpegError as exc:
                # A konténer olvasása megszakadt (pl. csonkolt fájl); innen
                # nem tudunk továbblépni, de a hibát nem hallgatjuk el.
                self.issues.append(DecodeIssue("demux_error", last_good, type(exc).__name__))
                break
            try:
                decoded = packet.decode()
            except av.error.FFmpegError as exc:
                self.issues.append(DecodeIssue("decode_error", last_good, type(exc).__name__))
                continue
            for frame in decoded:
                time_base = to_fraction(frame.time_base) or to_fraction(self._stream.time_base)
                rotation = int(frame.rotation or 0) % 360
                image = orient(np.asarray(frame.to_ndarray(format="bgr24")), rotation)
                yield DecodedFrame(
                    decode_index=decode_index,
                    pts=frame.pts,
                    time_base=time_base,
                    position_us=position_us(frame.pts, time_base),
                    rotation_deg=rotation,
                    corrupt=bool(frame.is_corrupt),
                    image=image,
                )
                last_good = decode_index
                decode_index += 1

    def close(self) -> None:
        """Lezárja a konténert és a fájlt."""
        self._container.close()
        self._handle.close()

    def __enter__(self) -> VideoDecoder:
        """Kontextuskezelő belépés."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Kontextuskezelő kilépés: erőforrások felszabadítása."""
        self.close()
