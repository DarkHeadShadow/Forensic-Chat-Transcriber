"""Szintetikus OCR-tesztminták (M4): magyar ékezetes szöveg valódi betűtípussal.

Cél:
    A plan.md 14. szakasza szerinti OCR-összevetés ground truth-a: CER/WER,
    ékezetek, számok, dátumok, emoji, üres találat – kategóriánként.

Felépítés:
    Minden minta egy buborék-szerű kép (kitöltőszín, szövegszín, belső
    margó) egy vagy két sor szöveggel, ismert referencia-szöveggel.
    Változók: betűtípus (a Windows rendszerbetűi), betűméret (px),
    stílus (világos bejövő, kék kimenő, sötét bejövő), romlás (nincs /
    tömörítés-szerű: 4:2:0 színaltömörítés + enyhe elmosás + JPEG).

Korlátozások:
    - Az Android a Roboto betűt használja, amely a fejlesztői gépen nincs;
      a Windows-betűk közelítések. Valós felvételen a pontosság eltérhet.
    - Emoji a Segoe UI Emoji színes betűjével; az emojit a referencia NEM
      tartalmazza (nem átírható jel), így a kitalált karakter mérhető.
    - Minden szöveg generált; ügyadatot nem tartalmaz.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

#: A Windows rendszerbetűk mappája.
FONT_DIR = Path(r"C:\Windows\Fonts")

#: A tesztben használt betűtípusok (fájlnév → rövid név).
FONTS = {"segoeui.ttf": "segoe", "arial.ttf": "arial", "calibri.ttf": "calibri",
         "tahoma.ttf": "tahoma", "verdana.ttf": "verdana"}

#: Emoji-betűtípus (színes).
EMOJI_FONT = "seguiemj.ttf"

#: Buborékstílusok: (kitöltés RGB, szöveg RGB).
STYLES = {
    "light_in": ((233, 233, 235), (27, 27, 29)),
    "blue_out": ((44, 107, 237), (255, 255, 255)),
    "dark_in": ((46, 46, 48), (238, 238, 238)),
}

#: Mintaszövegek kategóriánként (determinisztikus, generált).
TEXTS: dict[str, list[str]] = {
    "accented": [
        "Árvíztűrő tükörfúrógép",
        "Öt szép szűz lány őrült írót nyúz",
        "Hűtőgép és fűtőtest a műhelyben",
        "Ő is jönni fog, de késő lesz",
        "Üdvözlöm, köszönöm a gyors választ",
        "ÁRVÍZTŰRŐ TÜKÖRFÚRÓGÉP",
    ],
    "numbers": [
        "A kód: 482915, a szám 06301234567",
        "Összeg: 12 500 Ft, 3 db, 7,5%",
        "Rendelés #20481 kész",
    ],
    "dates": [
        "2026. 11. 29. 12:41",
        "Tegnap 23:05-kor írtam",
        "Nov 29, 9:07 PM",
    ],
    "mixed": [
        "Ok, see you at 5 – rendben",
        "Holnap meeting a lobbyban?",
    ],
    "multiline": [
        "Szia! Holnap délután ráérsz?\nMegbeszélnénk a részleteket.",
        "Elküldtem az összes fájlt.\nNézd meg, kérlek, és írj vissza.",
    ],
}

#: Emoji-minták: (megjelenítendő szöveg, referencia). Az emoji a referenciában
#: nem szerepel: nem átírható jel; ha az OCR karaktert „talál ki” helyette,
#: az mérhető hiba.
EMOJI_SAMPLES: list[tuple[str, str]] = [
    ("Jó reggelt \U0001F600", "Jó reggelt"),
    ("Köszi \U0001F44D", "Köszi"),
    ("\U0001F602\U0001F602", ""),
]


@dataclass(frozen=True)
class OcrSample:
    """Egy OCR-teszt minta.

    Attributes:
        sample_id: Egyedi azonosító.
        category: ``accented``, ``numbers``, ``dates``, ``mixed``, ``multiline``,
            ``emoji``, ``emoji_only`` vagy ``empty``.
        reference: A helyes szöveg (a sorok sortöréssel elválasztva).
        image: BGR kép.
        font: Betűtípus rövid neve.
        size_px: Betűméret pixelben.
        style: Buborékstílus.
        degraded: Tömörítés-szerű romlás alkalmazva-e.
    """

    sample_id: str
    category: str
    reference: str
    image: np.ndarray
    font: str
    size_px: int
    style: str
    degraded: bool


def fonts_available() -> bool:
    """Igaz, ha a szükséges rendszerbetűk elérhetők."""
    return all((FONT_DIR / name).is_file() for name in [*FONTS, EMOJI_FONT])


def _draw_line(draw: ImageDraw.ImageDraw, x: int, y: int, text: str,
               font: ImageFont.FreeTypeFont, emoji_font: ImageFont.FreeTypeFont,
               color: tuple[int, int, int]) -> None:
    """Egy sor kirajzolása; az emoji karaktereket az emoji-betűvel, színesen."""
    for char in text:
        if ord(char) >= 0x1F000:
            draw.text((x, y), char, font=emoji_font, embedded_color=True)
            x += int(emoji_font.getlength(char))
        else:
            draw.text((x, y), char, font=font, fill=color)
            x += int(font.getlength(char))


def render_bubble(text: str, font_file: str, size_px: int, style: str,
                  degraded: bool = False) -> np.ndarray:
    """Buborék-szerű kép a szöveggel.

    Args:
        text: A megjelenítendő szöveg (a sorok sortöréssel elválasztva).
        font_file: Betűfájl neve a :data:`FONT_DIR`-ben.
        size_px: Betűméret pixelben.
        style: :data:`STYLES` kulcs.
        degraded: Tömörítés-szerű romlás (4:2:0 + elmosás + JPEG 70).

    Returns:
        BGR kép.
    """
    fill, color = STYLES[style]
    font = ImageFont.truetype(str(FONT_DIR / font_file), size_px)
    emoji = ImageFont.truetype(str(FONT_DIR / EMOJI_FONT), size_px)
    lines = text.split("\n") if text else [""]
    pad_x, pad_y, line_h = round(size_px * 0.75), round(size_px * 0.5), round(size_px * 1.35)

    def width(line: str) -> int:
        """Egy sor szélessége (az emoji a saját betűjével mérve)."""
        return sum(int((emoji if ord(c) >= 0x1F000 else font).getlength(c)) for c in line)

    w = max([width(line) for line in lines] + [size_px * 3]) + 2 * pad_x
    h = line_h * len(lines) + 2 * pad_y
    image = Image.new("RGB", (w, h), fill)
    draw = ImageDraw.Draw(image)
    for i, line in enumerate(lines):
        _draw_line(draw, pad_x, pad_y + i * line_h, line, font, emoji, color)
    bgr = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    if degraded:
        bgr = _degrade(bgr)
    return np.ascontiguousarray(bgr)


def _degrade(image: np.ndarray) -> np.ndarray:
    """Tömörítés-szerű romlás: 4:2:0 színaltömörítés, enyhe elmosás, JPEG 70."""
    ycc = cv2.cvtColor(image, cv2.COLOR_BGR2YCrCb)
    h, w = ycc.shape[:2]
    for ch in (1, 2):
        small = cv2.resize(ycc[..., ch], (max(1, w // 2), max(1, h // 2)),
                           interpolation=cv2.INTER_AREA)
        ycc[..., ch] = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    out = cv2.GaussianBlur(cv2.cvtColor(ycc, cv2.COLOR_YCrCb2BGR), (0, 0), 0.6)
    ok, jpg = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 70])
    return np.asarray(cv2.imdecode(jpg, cv2.IMREAD_COLOR)) if ok else out


def build_dataset(sizes: tuple[int, ...] = (22, 30, 40), small: bool = False) -> list[OcrSample]:
    """A teljes (vagy kicsinyített) mintakészlet.

    Args:
        sizes: Betűméretek pixelben (≈ 16 sp szöveg 1,4–2,5 px/dp sűrűségen).
        small: Kicsinyített készlet (egy betűtípus, egy méret) gyors tesztekhez.

    Returns:
        A minták listája, determinisztikus sorrendben.
    """
    fonts = ["segoeui.ttf"] if small else list(FONTS)
    sizes = sizes[1:2] if small else sizes
    samples: list[OcrSample] = []
    for font in fonts:
        for size in sizes:
            for style in STYLES:
                for degraded in (False, True):
                    tag = f"{FONTS[font]}-{size}-{style}-{'d' if degraded else 'c'}"
                    for category, texts in TEXTS.items():
                        for i, text in enumerate(texts):
                            samples.append(OcrSample(
                                f"{tag}-{category}-{i}", category, text,
                                render_bubble(text, font, size, style, degraded),
                                FONTS[font], size, style, degraded))
                    for i, (shown, reference) in enumerate(EMOJI_SAMPLES):
                        category = "emoji_only" if not reference else "emoji"
                        samples.append(OcrSample(
                            f"{tag}-{category}-{i}", category, reference,
                            render_bubble(shown, font, size, style, degraded),
                            FONTS[font], size, style, degraded))
                    samples.append(OcrSample(
                        f"{tag}-empty", "empty", "",
                        render_bubble("", font, size, style, degraded),
                        FONTS[font], size, style, degraded))
    return samples
