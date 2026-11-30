"""Szintetikus, Signal Android-szerű chatképernyők generálása annotációval (M3).

Cél:
    A layout-felismerő mérhető tesztelése olyan képernyőkön, amelyeknél minden
    régió (buborék, irány, csonkoltság, idézet, lábléc, feladócímke, reakció,
    avatar, csatolmány, dátumelválasztó, fejléc, beviteli sáv) pontos
    helyzete ismert (ground truth).

Elrendezési modell (dp egységben, ``d = szélesség / 360`` px/dp):
    - fejléc: állapotsor 24 dp + eszköztár 56 dp (vissza nyíl, 40 dp avatar,
      cím, ikonok); háttere a beszélgetés hátterével azonos;
    - buborék: 18 dp sarokkerekítés, 12/8 dp belső margó, kimenő jobbra
      (12 dp margó), bejövő balra (12 dp, csoportban 44 dp az avatar miatt),
      a túloldalon legalább 64 dp szabad hely;
    - lábléc (idő, kimenőnél kézbesítési jelzés) saját sorban, jobb oldalt,
      kisebb betűvel; idézet a buborék tetején, eltérő kitöltéssel, bal oldali
      színes sávval; reakció a buborék alján, háttérszínű körvonallal;
    - beviteli sáv 64 dp: lekerekített szövegmező és kerek küldés gomb.

Korlátozások:
    - A modell nyilvános képernyőképek alapján közelít, NEM a valódi Signal
      felület pixelpontos mása; a valós felvételeken mért pontosság ettől
      eltérhet (M8 benchmark). A felismerő és a generátor ugyanarra a
      modellre épül, ezért az itt mért pontosság felső becslés.
    - Minden szöveg generált ASCII ("Uzenet 12 ..."); ügyadatot nem tartalmaz.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

#: Sortörés (a szövegek összefűzéséhez).
NEWLINE = chr(10)

#: Bbox: (x, y, szélesség, magasság) pixelben.
Box = tuple[int, int, int, int]

#: Témák: háttér, bejövő buborék, kimenő buborék, bejövő szöveg, kimenő szöveg,
#: másodlagos szöveg, beviteli mező, idézet (bejövő), idézet (kimenő), reakció.
THEMES: dict[str, dict[str, tuple[int, int, int]]] = {
    "light": {
        "bg": (255, 255, 255), "in": (235, 233, 233), "out": (237, 107, 44),
        "in_text": (29, 27, 27), "out_text": (255, 255, 255), "muted": (128, 124, 124),
        "field": (243, 241, 241), "quote_in": (214, 211, 211), "quote_out": (196, 74, 22),
        "reaction": (243, 241, 241), "accent": (237, 107, 44),
    },
    "dark": {
        "bg": (27, 27, 29), "in": (48, 46, 46), "out": (237, 107, 44),
        "in_text": (238, 238, 238), "out_text": (255, 255, 255), "muted": (150, 150, 150),
        "field": (44, 42, 42), "quote_in": (72, 70, 70), "quote_out": (196, 74, 22),
        "reaction": (52, 50, 50), "accent": (237, 107, 44),
    },
}

#: Csoportos feladók címkeszínei (BGR).
SENDER_COLORS = [(40, 120, 220), (60, 160, 60), (170, 80, 170), (30, 140, 200)]


@dataclass
class Message:
    """Egy generálandó üzenet leírása.

    Attributes:
        outgoing: Kimenő (jobb oldali) üzenet-e.
        lines: A törzsszöveg sorai.
        time: A láblécben megjelenő idő.
        quote: Idézett üzenet (szerző, szöveg) vagy ``None``.
        reaction: Reakció-darabszám, vagy ``None``.
        attachment: Van-e képcsatolmány.
        sender: Csoportban a feladó indexe (csak bejövőnél), különben ``None``.
        date_before: Előtte megjelenő dátumelválasztó szöveg, vagy ``None``.
    """

    outgoing: bool
    lines: list[str]
    time: str = "12:41"
    quote: tuple[str, str] | None = None
    reaction: int | None = None
    attachment: bool = False
    sender: int | None = None
    date_before: str | None = None


@dataclass
class TruthBubble:
    """Egy buborék ground truth annotációja (képernyő-koordinátában)."""

    bbox: Box
    direction: str
    partial_top: bool = False
    partial_bottom: bool = False
    quote: Box | None = None
    footer: Box | None = None
    sender: Box | None = None
    reaction: Box | None = None
    attachment: Box | None = None
    avatar: Box | None = None
    body_text: str = ""
    sender_text: str | None = None
    footer_text: str | None = None
    quote_text: str | None = None
    #: Az üzenet sorszáma a bemeneti listában (az M8 benchmark ground truth-jához:
    #: melyik buborék melyik üzenet, képkockánként).
    message_index: int = -1


@dataclass
class TruthScreen:
    """Egy képernyő ground truth annotációja."""

    theme: str
    header_bottom: int
    composer_top: int
    bubbles: list[TruthBubble] = field(default_factory=list)
    date_separators: list[Box] = field(default_factory=list)


def _text_scale(px: float) -> float:
    """A Hershey betűtípus skálája a kívánt nagybetű-magassághoz (px)."""
    return px / 22.0


#: Ha be van állítva, a szöveg TrueType betűvel (Pillow) rajzolódik a Hershey
#: helyett: (normál, félkövér) betűfájl. Csak a render_signal_screen állítja.
_TTF: tuple[str, str] | None = None


def _ttf(px: float, bold: bool):  # noqa: ANN202 - Pillow betűobjektum
    """A beállított TrueType betű a kívánt nagybetű-magassághoz (≈ 0,7 em)."""
    from PIL import ImageFont

    assert _TTF is not None
    return ImageFont.truetype(_TTF[1] if bold else _TTF[0], max(6, round(px / 0.7)))


def _put(img: np.ndarray, text: str, x: int, y_base: int, px: float,
         color: tuple[int, int, int], bold: bool = False) -> Box:
    """Szöveget rajzol; visszaadja a tényleges befoglaló téglalapját."""
    if _TTF is not None:
        from PIL import Image, ImageDraw

        font = _ttf(px, bold)
        left, top, right, bottom = font.getbbox(text, anchor="ls")
        x0, y0 = max(0, x + left - 2), max(0, y_base + top - 2)
        x1 = min(img.shape[1], x + right + 2)
        y1 = min(img.shape[0], y_base + bottom + 2)
        region = Image.fromarray(np.ascontiguousarray(img[y0:y1, x0:x1, ::-1]))
        ImageDraw.Draw(region).text((x - x0, y_base - y0), text, font=font,
                                    fill=tuple(int(v) for v in color[::-1]), anchor="ls")
        img[y0:y1, x0:x1] = np.asarray(region)[:, :, ::-1]
        return (x + left, y_base + top, right - left, bottom - top)
    scale = _text_scale(px)
    thick = max(1, round(px / 9)) + (1 if bold else 0)
    (w, h), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
    cv2.putText(img, text, (x, y_base), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick,
                cv2.LINE_AA)
    return (x, y_base - h, w, h + base)


def _text_width(text: str, px: float, bold: bool = False) -> int:
    """A szöveg szélessége pixelben."""
    if _TTF is not None:
        return int(_ttf(px, bold).getlength(text))
    scale = _text_scale(px)
    thick = max(1, round(px / 9)) + (1 if bold else 0)
    return int(cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)[0][0])


def rounded_rect(img: np.ndarray, box: Box, radius: int, color: tuple[int, int, int]) -> None:
    """Kitöltött, lekerekített sarkú téglalap."""
    x, y, w, h = box
    r = max(0, min(radius, w // 2, h // 2))
    cv2.rectangle(img, (x + r, y), (x + w - 1 - r, y + h - 1), color, -1)
    cv2.rectangle(img, (x, y + r), (x + w - 1, y + h - 1 - r), color, -1)
    for cx, cy in ((x + r, y + r), (x + w - 1 - r, y + r), (x + r, y + h - 1 - r),
                   (x + w - 1 - r, y + h - 1 - r)):
        cv2.circle(img, (cx, cy), r, color, -1, cv2.LINE_AA)


def _photo(w: int, h: int, seed: int) -> np.ndarray:
    """Mesterséges „fénykép”: színátmenet és véletlen alakzatok."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    img = np.zeros((h, w, 3), np.uint8)
    img[..., 0] = (xx * 255 // max(1, w - 1)).astype(np.uint8)
    img[..., 1] = (yy * 255 // max(1, h - 1)).astype(np.uint8)
    img[..., 2] = 120
    for _ in range(12):
        color = tuple(int(c) for c in rng.integers(0, 255, 3))
        cv2.circle(img, (int(rng.integers(0, w)), int(rng.integers(0, h))),
                   int(rng.integers(5, max(6, w // 5))), color, -1)
    return img


def render_signal_screen(
    messages: list[Message],
    *,
    width: int = 1080,
    height: int = 2400,
    theme: str = "light",
    font_scale: float = 1.0,
    scroll: int = 0,
    group: bool = False,
    seed: int = 0,
    font_file: str | None = None,
) -> tuple[np.ndarray, TruthScreen]:
    """Szintetikus Signal-szerű képernyőt rajzol annotációval.

    Args:
        messages: Az üzenetek időrendben (felülről lefelé).
        width: Képszélesség (px).
        height: Képmagasság (px).
        theme: ``"light"`` vagy ``"dark"``.
        font_scale: Rendszer betűméret-szorzó (0,85–1,3).
        scroll: A beszélgetés görgetése px-ben (pozitív = lejjebb); a
            nézetablak szélén levő buborékok csonkoltak lesznek.
        group: Csoportos beszélgetés (avatarok, feladócímkék).
        seed: Véletlenmag a csatolmányképekhez.
        font_file: TrueType betűfájl (pl. ``C:/Windows/Fonts/segoeui.ttf``) a
            Hershey helyett – ékezetes (magyar) szöveghez; a félkövér változat
            ugyanabban a mappában ``…b.ttf`` néven (ha nincs, a normál).

    Returns:
        (BGR kép, ground truth).
    """
    global _TTF
    if font_file is not None:
        bold = font_file[:-4] + "b.ttf"
        from pathlib import Path as _P

        _TTF = (font_file, bold if _P(bold).is_file() else font_file)
    try:
        return _render(messages, width=width, height=height, theme=theme,
                       font_scale=font_scale, scroll=scroll, group=group, seed=seed)
    finally:
        _TTF = None


def _render(messages: list[Message], *, width: int, height: int, theme: str,
            font_scale: float, scroll: int, group: bool,
            seed: int) -> tuple[np.ndarray, TruthScreen]:
    """A tényleges rajzolás (lásd :func:`render_signal_screen`)."""
    c = THEMES[theme]
    d = width / 360.0
    dp = lambda v: round(v * d)  # noqa: E731 - rövid, lokális egységváltó
    body_px = 16 * 0.7 * d * font_scale
    small_px = 12 * 0.7 * d * font_scale
    sender_px = 14 * 0.7 * d * font_scale
    line_h = round(body_px * 1.9)
    small_h = round(small_px * 2.0)
    header_h = dp(80)
    composer_h = dp(64)
    view_top, view_bottom = header_h, height - composer_h

    # --- Beszélgetés-vászon (görgethető), utána nézetablak-kivágás -------------
    canvas_h = view_bottom - view_top + scroll + dp(4000)
    canvas = np.full((canvas_h, width, 3), c["bg"], np.uint8)
    y = dp(12)
    raw: list[TruthBubble] = []
    dates: list[Box] = []
    for i, msg in enumerate(messages):
        if msg.date_before:
            y += dp(8)
            tw = _text_width(msg.date_before, 13 * 0.7 * d * font_scale)
            dates.append(_put(canvas, msg.date_before, (width - tw) // 2,
                              y + round(13 * 0.7 * d * font_scale), 13 * 0.7 * d * font_scale,
                              c["muted"]))
            y += dp(28)
        incoming = not msg.outgoing
        avatar_space = dp(44) if group and incoming else 0
        max_w = width - dp(12) - dp(64) - avatar_space
        pad_x, pad_y = dp(12), dp(8)
        # Tartalom szélessége.
        # Sortördelés szóhatáron (a valódi felület is tördel); a ground truth
        # a tördelt sorokat tartalmazza.
        lines = _wrap(msg.lines, max_w - 2 * dp(12), body_px)
        widths = [_text_width(t, body_px) for t in lines]
        if group and incoming and msg.sender is not None:
            widths.append(_text_width(f"Tag {msg.sender}", sender_px, bold=True))
        if msg.quote:
            widths.append(max(_text_width(msg.quote[0], small_px * 1.1, True),
                              _text_width(msg.quote[1], small_px * 1.1)) + dp(16))
        footer_text = msg.time
        widths.append(_text_width(footer_text, small_px) + (dp(22) if msg.outgoing else 0))
        inner_w = max(widths)
        if msg.attachment:
            inner_w = max(inner_w, round(max_w * 0.8) - 2 * pad_x)
        bw = min(max_w, inner_w + 2 * pad_x)
        # Magasság.
        h = pad_y
        if group and incoming and msg.sender is not None:
            h += round(sender_px * 1.9)
        quote_h = round(small_px * 1.1 * 1.9) * 2 + dp(10) if msg.quote else 0
        h += quote_h + (dp(6) if msg.quote else 0)
        att_h = dp(150) if msg.attachment else 0
        h += att_h + (dp(6) if msg.attachment else 0)
        h += line_h * len(lines) + small_h + pad_y
        bx = width - dp(12) - bw if msg.outgoing else dp(12) + avatar_space
        bubble: Box = (bx, y, bw, h)
        fill = c["out"] if msg.outgoing else c["in"]
        text_color = c["out_text"] if msg.outgoing else c["in_text"]
        rounded_rect(canvas, bubble, dp(18), fill)
        truth = TruthBubble(bbox=bubble, direction="outgoing" if msg.outgoing else "incoming",
                            body_text=NEWLINE.join(lines), footer_text=msg.time)
        if msg.quote:
            truth.quote_text = msg.quote[0] + NEWLINE + msg.quote[1]
        if group and incoming and msg.sender is not None:
            truth.sender_text = f"Tag {msg.sender}"
        cy = y + pad_y
        if group and incoming and msg.sender is not None:
            color = SENDER_COLORS[msg.sender % len(SENDER_COLORS)]
            truth.sender = _put(canvas, f"Tag {msg.sender}", bx + pad_x,
                                cy + round(sender_px * 1.35), sender_px, color, bold=True)
            cy += round(sender_px * 1.9)
        if msg.quote:
            qbox: Box = (bx + dp(6), cy, bw - dp(12), quote_h)
            rounded_rect(canvas, qbox, dp(8), c["quote_out"] if msg.outgoing else c["quote_in"])
            cv2.rectangle(canvas, (qbox[0], qbox[1] + dp(4)),
                          (qbox[0] + dp(3), qbox[1] + quote_h - dp(4)), c["accent"]
                          if incoming else (255, 255, 255), -1)
            qh = round(small_px * 1.1 * 1.9)
            _put(canvas, msg.quote[0], qbox[0] + dp(10), cy + dp(4) + round(qh * 0.75),
                 small_px * 1.1, text_color, bold=True)
            _put(canvas, msg.quote[1], qbox[0] + dp(10), cy + dp(4) + qh + round(qh * 0.75),
                 small_px * 1.1, text_color)
            truth.quote = qbox
            cy += quote_h + dp(6)
        if msg.attachment:
            aw = bw - 2 * dp(4)
            abox: Box = (bx + dp(4), cy, aw, att_h)
            canvas[cy:cy + att_h, abox[0]:abox[0] + aw] = _photo(aw, att_h, seed + i)
            truth.attachment = abox
            cy += att_h + dp(6)
        for text in lines:
            _put(canvas, text, bx + pad_x, cy + round(line_h * 0.72), body_px, text_color)
            cy += line_h
        fx = bx + bw - pad_x - _text_width(footer_text, small_px) - (dp(22) if msg.outgoing
                                                                       else 0)
        fbox = _put(canvas, footer_text, fx, cy + round(small_h * 0.7), small_px,
                    text_color if msg.outgoing else c["muted"])
        if msg.outgoing:
            # Kézbesítési jelzés: két kis pipa.
            px0, py0 = fbox[0] + fbox[2] + dp(4), cy + round(small_h * 0.45)
            for off in (0, dp(6)):
                cv2.polylines(canvas, [np.array([[px0 + off, py0], [px0 + off + dp(3),
                                                  py0 + dp(4)], [px0 + off + dp(9), py0 - dp(4)]],
                                                 np.int32)], False, text_color, max(1, dp(1.2)),
                              cv2.LINE_AA)
            fbox = (fbox[0], min(fbox[1], py0 - dp(4)), px0 + dp(15) - fbox[0],
                    max(fbox[1] + fbox[3], py0 + dp(4)) - min(fbox[1], py0 - dp(4)))
        truth.footer = fbox
        if group and incoming:
            r = dp(14)
            center = (dp(8) + r, y + h - r)
            cv2.circle(canvas, center, r, SENDER_COLORS[(msg.sender or 0) % 4], -1, cv2.LINE_AA)
            truth.avatar = (center[0] - r, center[1] - r, 2 * r, 2 * r)
        y += h
        if msg.reaction is not None:
            rw, rh = dp(44), dp(26)
            rx = bx + bw - rw - dp(8) if msg.outgoing else bx + dp(8)
            ry = y - dp(8)
            # Háttérszínű körvonal (a valódi felületen is elválasztja a buboréktól).
            rounded_rect(canvas, (rx - dp(2), ry - dp(2), rw + dp(4), rh + dp(4)), rh // 2 + dp(2),
                         c["bg"])
            rounded_rect(canvas, (rx, ry, rw, rh), rh // 2, c["reaction"])
            cv2.circle(canvas, (rx + dp(13), ry + rh // 2), dp(7), (40, 200, 250), -1, cv2.LINE_AA)
            _put(canvas, str(msg.reaction), rx + dp(24), ry + rh // 2 + round(small_px / 2),
                 small_px, c["muted"])
            truth.reaction = (rx, ry, rw, rh)
            y += dp(20)
        truth.message_index = i
        raw.append(truth)
        y += dp(8) if i + 1 < len(messages) and messages[i + 1].outgoing == msg.outgoing \
            else dp(16)

    # --- Képernyő összeállítása ------------------------------------------------
    screen = np.full((height, width, 3), c["bg"], np.uint8)
    view_h = view_bottom - view_top
    screen[view_top:view_bottom] = canvas[scroll:scroll + view_h]
    _draw_header(screen, c, d, font_scale)
    _draw_composer(screen, c, d, view_bottom)

    truth_screen = TruthScreen(theme=theme, header_bottom=view_top, composer_top=view_bottom)

    def to_screen(box: Box | None) -> Box | None:
        """Vászon-koordinátából képernyő-koordinátába, a nézetablakra vágva."""
        if box is None:
            return None
        x, yy, w, h = box
        top = max(yy - scroll, 0) + view_top
        bottom = min(yy + h - scroll, view_h) + view_top
        if bottom <= top:
            return None
        return (x, top, w, bottom - top)

    min_visible = dp(10)
    for tb in raw:
        x, yy, w, h = tb.bbox
        top, bottom = yy - scroll, yy + h - scroll
        # 10 dp-nél kisebb látható szelet nem annotált (információt nem hordoz,
        # és a felismerő nyitó szűrője – 9 dp – eltünteti; dokumentált korlát).
        if min(bottom, view_h) - max(top, 0) < min_visible:
            continue
        box = to_screen(tb.bbox)
        assert box is not None
        truth_screen.bubbles.append(TruthBubble(
            bbox=box, direction=tb.direction,
            partial_top=top < 0, partial_bottom=bottom > view_h,
            # Nem-szöveges alrégiók: a látható (vágott) rész is annotált; a
            # szöveges alrégiók (lábléc, feladó) és a levágott avatar (félkör nem
            # azonosítható megbízhatóan) csak teljesen látható esetben.
            quote=to_screen(tb.quote), footer=_full(tb.footer, to_screen),
            sender=_full(tb.sender, to_screen), reaction=to_screen(tb.reaction),
            attachment=to_screen(tb.attachment), avatar=_full(tb.avatar, to_screen),
            body_text=tb.body_text, sender_text=tb.sender_text, footer_text=tb.footer_text,
            quote_text=tb.quote_text, message_index=tb.message_index,
        ))
    truth_screen.date_separators = [b for b in (_full(x, to_screen) for x in dates) if b]
    return screen, truth_screen


def _wrap(lines: list[str], limit: int, px: float) -> list[str]:
    """Sorok tördelése szóhatáron, hogy egyik se legyen szélesebb ``limit`` px-nél."""
    out: list[str] = []
    for line in lines:
        current = ""
        for word in line.split(" "):
            candidate = f"{current} {word}".strip()
            if current and _text_width(candidate, px) > limit:
                out.append(current)
                current = word
            else:
                current = candidate
        out.append(current)
    return out


def _full(box: Box | None, convert: object) -> Box | None:
    """Csak a teljesen látható alrégiót adja vissza (a részlegeset nem annotáljuk)."""
    if box is None:
        return None
    converted = convert(box)  # type: ignore[operator]
    if converted is None or converted[3] != box[3]:
        return None
    return converted  # type: ignore[no-any-return]


def _draw_header(img: np.ndarray, c: dict[str, tuple[int, int, int]], d: float,
                 font_scale: float) -> None:
    """Állapotsor és eszköztár (a beszélgetés hátterével azonos alapon)."""
    dp = lambda v: round(v * d)  # noqa: E731
    _put(img, "9:41", dp(16), dp(17), 12 * 0.7 * d, c["in_text"])
    for k in range(3):
        cv2.rectangle(img, (img.shape[1] - dp(20 + 14 * k), dp(8)),
                      (img.shape[1] - dp(10 + 14 * k), dp(17)), c["in_text"], -1)
    mid = dp(24 + 28)
    cv2.line(img, (dp(16), mid), (dp(32), mid), c["in_text"], max(1, dp(2)), cv2.LINE_AA)
    cv2.line(img, (dp(16), mid), (dp(23), mid - dp(7)), c["in_text"], max(1, dp(2)), cv2.LINE_AA)
    cv2.line(img, (dp(16), mid), (dp(23), mid + dp(7)), c["in_text"], max(1, dp(2)), cv2.LINE_AA)
    cv2.circle(img, (dp(64), mid), dp(20), (180, 140, 90), -1, cv2.LINE_AA)
    _put(img, "Kapcsolat", dp(92), mid + dp(2), 18 * 0.7 * d * min(font_scale, 1.15),
         c["in_text"], bold=True)
    for k in range(3):
        cv2.circle(img, (img.shape[1] - dp(24 + 40 * k), mid), dp(9), c["in_text"], max(1, dp(2)),
                   cv2.LINE_AA)


def _draw_composer(img: np.ndarray, c: dict[str, tuple[int, int, int]], d: float,
                   top: int) -> None:
    """Beviteli sáv: lekerekített szövegmező és kerek küldés gomb."""
    dp = lambda v: round(v * d)  # noqa: E731
    w = img.shape[1]
    rounded_rect(img, (dp(8), top + dp(12), w - dp(64), dp(40)), dp(20), c["field"])
    _put(img, "Uzenet", dp(24), top + dp(37), 16 * 0.7 * d, c["muted"])
    cv2.circle(img, (w - dp(28), top + dp(32)), dp(20), c["accent"], -1, cv2.LINE_AA)


def sample_conversation(seed: int, count: int = 14, group: bool = False,
                        features: bool = True, hungarian: bool = False) -> list[Message]:
    """Determinisztikus, változatos üzenetsor (idézet, reakció, csatolmány, dátum).

    Args:
        seed: Véletlenmag.
        count: Üzenetek száma.
        group: Csoportos (feladóindexekkel).
        features: Idézet, reakció, csatolmány és dátumelválasztó is legyen.
        hungarian: Ékezetes magyar szöveg (TrueType betűvel rajzolandó).

    Returns:
        Az üzenetek listája.
    """
    rng = np.random.default_rng(seed)
    if hungarian:
        # Ékezetes magyar szavak (TrueType betűvel rajzolandó: font_file).
        words = ["árvíztűrő", "tükörfúrógép", "holnap", "rendben", "köszönöm", "találkozó",
                 "óra", "perc", "ő", "fűtés", "hűtő", "őszi", "üzenet", "kérlek", "jövő"]
    else:
        words = ["lorem", "ipsum", "dolor", "sit", "amet", "holnap", "rendben", "koszi",
             "talalkozo", "ora", "perc", "ok", "foto", "uzenet"]
    out: list[Message] = []
    for i in range(count):
        outgoing = bool(rng.random() < 0.5)
        lines = [
            f"{'Üzenet' if hungarian else 'Uzenet'} {i} "
            + " ".join(rng.choice(words, size=int(rng.integers(1, 4))))
            for _ in range(int(rng.integers(1, 4)))
        ]
        msg = Message(outgoing=outgoing, lines=lines, time=f"{9 + i // 6}:{(i * 7) % 60:02d}")
        if group and not outgoing:
            msg.sender = int(rng.integers(0, 4))
        if features:
            if i % 5 == 2:
                msg.quote = ("Tag 1" if outgoing else "Te",
                             f"{'Idézett' if hungarian else 'Idezett'} {i - 1}")
            if i % 4 == 3:
                msg.reaction = int(rng.integers(1, 4))
            if i % 7 == 5:
                msg.attachment = True
            if i % 6 == 0:
                msg.date_before = f"Nov {20 + i // 6}"
        out.append(msg)
    return out


# =============================================================================
# Nem támogatott (idegen) felületek – hamis pozitív próbához (M3 elfogadás)
# =============================================================================


def foreign_screens(width: int = 1080, height: int = 2400) -> dict[str, np.ndarray]:
    """Nem Signal-szerű képernyők, amelyeken a felismerő nem jelezhet buborékot.

    Returns:
        Név → BGR kép. Mind mesterséges.
    """
    rng = np.random.default_rng(42)
    d = width / 360.0
    dp = lambda v: round(v * d)  # noqa: E731
    screens: dict[str, np.ndarray] = {}
    screens["zaj"] = rng.integers(0, 256, (height, width, 3), dtype=np.uint8)
    bars = np.zeros((height, width, 3), np.uint8)
    colors = [(255, 255, 255), (0, 255, 255), (255, 255, 0), (0, 255, 0), (255, 0, 255),
              (0, 0, 255), (255, 0, 0), (0, 0, 0)]
    for i, color in enumerate(colors):
        bars[:, i * width // 8:(i + 1) * width // 8] = color
    screens["szinsav"] = bars
    doc = np.full((height, width, 3), 255, np.uint8)
    for k in range(60):
        _put(doc, "Lorem ipsum dolor sit amet consectetur adipiscing elit sed do",
             dp(16), dp(60) + k * dp(22), 11 * d * 0.7, (30, 30, 30))
    screens["dokumentum"] = doc
    cards = np.full((height, width, 3), (245, 245, 245), np.uint8)
    for k in range(10):
        rounded_rect(cards, (dp(16), dp(100) + k * dp(70), width - dp(32), dp(60)), dp(12),
                     (255, 255, 255))
        _put(cards, f"Beallitas {k}", dp(32), dp(100) + k * dp(70) + dp(36), 16 * 0.7 * d,
             (30, 30, 30))
    screens["beallitasok"] = cards
    discord = np.full((height, width, 3), (54, 57, 63), np.uint8)
    for k in range(14):
        y = dp(90) + k * dp(56)
        cv2.circle(discord, (dp(30), y + dp(16)), dp(16), (200, 120, 90), -1, cv2.LINE_AA)
        _put(discord, f"Felhasznalo {k}", dp(56), y + dp(12), 14 * 0.7 * d, (230, 230, 230))
        _put(discord, "uzenet szovege lorem ipsum", dp(56), y + dp(32), 14 * 0.7 * d,
             (200, 200, 200))
    screens["lista_buborek_nelkul"] = discord
    wall, _ = render_signal_screen(sample_conversation(3), width=width, height=height)
    pattern = rng.integers(0, 60, (height, width, 1), dtype=np.uint8)
    mask = np.all(wall == (255, 255, 255), axis=2, keepdims=True)
    screens["tapetas_chat"] = np.where(mask, (180 + pattern).astype(np.uint8).repeat(3, 2), wall)
    photo = np.zeros((height, width, 3), np.uint8)
    yy, xx = np.mgrid[0:height, 0:width]
    photo[..., 0] = (xx * 255 // width).astype(np.uint8)
    photo[..., 1] = (yy * 255 // height).astype(np.uint8)
    photo[..., 2] = ((xx + yy) * 127 // (width + height)).astype(np.uint8)
    screens["fenykep"] = photo
    return screens
