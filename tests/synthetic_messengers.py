"""Szintetikus WhatsApp- és Viber-szerű Android chatképernyők annotációval (M9).

Cél:
    A plan.md 9. szakasza (M9): „adapterenként külön fixture és benchmark”. A
    generátor a Signal-generátorral (``synthetic_signal``) azonos ground
    truth-ot ad (``TruthScreen`` / ``TruthBubble``), így a layout-mérés
    (``fct_engine.layout.evaluate``) és az e2e benchmark változatlanul
    használható. A Signal-generátor szándékosan nem változik: az ``e2e-v1``
    videók lenyomata (manifest) így reprodukálható marad.

Elrendezési modellek (dp egységben, ``d = szélesség / 360`` px/dp):

    WhatsApp:
        - mintás „doodle” tapéta (vékony vonalas minta, a képernyőhöz rögzítve,
          NEM görög az üzenetekkel);
        - tömör, színes fejléc (80 dp), lebegő beviteli mező és kerek gomb;
        - 8 dp sarokkerekítés, „farok” a sorozat első buborékán, 4 dp köz a
          sorozaton belül;
        - lábléc (idő, kimenőnél kék pipák) az utolsó sor végén, ha elfér,
          különben saját sorban;
        - dátum-pirula, reakció-pirula a buborék alján.

    Viber:
        - egyszínű háttér, háttérszínű fejléc (mint Signalban);
        - 16 dp sarokkerekítés, alacsony kontrasztú bejövő buborék;
        - lábléc (idő, kimenőnél pipa) a buborékon KÍVÜL, a túloldalon, a
          buborék aljához igazítva; az annotált buborék-befoglaló a buborékot
          és a láthatóan teljes időt együtt tartalmazza (a forráskivágás
          egysége);
        - dátum-pirula; reakció nincs modellezve.

Korlátozások:
    - A modellek nyilvános képernyőképek alapján közelítenek, NEM a valódi
      felületek pixelpontos másai; a felismerő és a generátor ugyanarra a
      modellre épül, ezért az itt mért pontosság felső becslés.
    - Minden szöveg generált; ügyadatot nem tartalmaz.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

import synthetic_signal as base
from synthetic_signal import (
    NEWLINE,
    SENDER_COLORS,
    Box,
    Message,
    TruthBubble,
    TruthScreen,
    _full,
    _photo,
    _put,
    _text_width,
    _wrap,
    rounded_rect,
)

#: A támogatott (szintetikus) alkalmazások.
APPS = ("whatsapp", "viber")

#: Színek (BGR) alkalmazásonként és témánként.
COLORS: dict[str, dict[str, dict[str, tuple[int, int, int]]]] = {
    "whatsapp": {
        "light": {
            "bg": (226, 234, 239), "doodle": (198, 210, 216), "header": (255, 255, 255),
            "header_text": (33, 27, 17), "in": (255, 255, 255), "out": (211, 253, 217),
            "in_text": (33, 27, 17), "out_text": (33, 27, 17), "muted": (129, 119, 102),
            "quote_in": (235, 232, 232), "quote_out": (188, 236, 196),
            "quote_bar": (191, 96, 165), "reaction": (255, 255, 255),
            "date": (250, 252, 253), "field": (255, 255, 255), "accent": (101, 168, 0),
            "tick": (235, 189, 83),
        },
        "dark": {
            "bg": (26, 20, 11), "doodle": (48, 40, 30), "header": (52, 44, 31),
            "header_text": (239, 237, 233), "in": (51, 44, 32), "out": (75, 92, 0),
            "in_text": (239, 237, 233), "out_text": (239, 237, 233),
            "muted": (160, 150, 134), "quote_in": (30, 24, 14), "quote_out": (52, 68, 0),
            "quote_bar": (191, 96, 165), "reaction": (51, 44, 32), "date": (44, 36, 26),
            "field": (51, 44, 32), "accent": (101, 168, 0), "tick": (235, 189, 83),
        },
    },
    "viber": {
        "light": {
            "bg": (255, 255, 255), "header": (255, 255, 255), "header_text": (31, 31, 31),
            "in": (240, 236, 236), "out": (251, 220, 228), "in_text": (31, 31, 31),
            "out_text": (31, 31, 31), "muted": (140, 135, 135), "quote_in": (220, 215, 215),
            "quote_out": (240, 200, 210), "quote_bar": (242, 96, 115),
            "date": (232, 228, 228), "field": (243, 241, 241), "accent": (242, 96, 115),
            "tick": (242, 96, 115),
        },
        "dark": {
            "bg": (20, 18, 18), "header": (20, 18, 18), "header_text": (235, 235, 235),
            "in": (52, 46, 46), "out": (130, 64, 75), "in_text": (235, 235, 235),
            "out_text": (235, 235, 235), "muted": (150, 145, 145), "quote_in": (75, 68, 68),
            "quote_out": (160, 86, 98), "quote_bar": (242, 96, 115), "date": (50, 45, 45),
            "field": (40, 36, 36), "accent": (242, 96, 115), "tick": (242, 96, 115),
        },
    },
}


@dataclass(frozen=True)
class Geometry:
    """Egy alkalmazás elrendezési méretei (dp, illetve sp a betűknél)."""

    radius: float
    side: float
    avatar: float
    reserve: float
    pad_x: float
    pad_y: float
    gap_same: float
    gap_change: float
    body_sp: float
    small_sp: float
    sender_sp: float
    date_sp: float
    line_factor: float


#: Az alkalmazások elrendezése.
GEOMETRY = {
    "whatsapp": Geometry(radius=8, side=10, avatar=0, reserve=56, pad_x=9, pad_y=6,
                         gap_same=4, gap_change=10, body_sp=15.5, small_sp=11,
                         sender_sp=13.5, date_sp=12.5, line_factor=1.8),
    "viber": Geometry(radius=16, side=12, avatar=44, reserve=76, pad_x=12, pad_y=8,
                      gap_same=6, gap_change=14, body_sp=15, small_sp=11, sender_sp=13.5,
                      date_sp=12.5, line_factor=1.85),
}


def render_messenger_screen(
    app: str,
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
    """Szintetikus WhatsApp- vagy Viber-szerű képernyőt rajzol annotációval.

    Args:
        app: ``"whatsapp"`` vagy ``"viber"``.
        messages: Az üzenetek időrendben (felülről lefelé).
        width: Képszélesség (px).
        height: Képmagasság (px).
        theme: ``"light"`` vagy ``"dark"``.
        font_scale: Rendszer betűméret-szorzó (0,85–1,3).
        scroll: A beszélgetés görgetése px-ben (pozitív = lejjebb).
        group: Csoportos beszélgetés (feladócímkék; Vibernél avatar is).
        seed: Véletlenmag a csatolmányképekhez.
        font_file: TrueType betűfájl (ékezetes szöveghez), lásd
            :func:`synthetic_signal.render_signal_screen`.

    Returns:
        (BGR kép, ground truth).
    """
    if app not in APPS:
        raise ValueError(f"ismeretlen alkalmazás: {app}")
    if font_file is not None:
        bold = font_file[:-4] + "b.ttf"
        from pathlib import Path as _P

        base._TTF = (font_file, bold if _P(bold).is_file() else font_file)
    try:
        return _render(app, messages, width=width, height=height, theme=theme,
                       font_scale=font_scale, scroll=scroll, group=group, seed=seed)
    finally:
        base._TTF = None


def _render(app: str, messages: list[Message], *, width: int, height: int, theme: str,
            font_scale: float, scroll: int, group: bool,
            seed: int) -> tuple[np.ndarray, TruthScreen]:
    """A tényleges rajzolás (lásd :func:`render_messenger_screen`)."""
    c = COLORS[app][theme]
    g = GEOMETRY[app]
    whatsapp = app == "whatsapp"
    d = width / 360.0

    def dp(value: float) -> int:
        """Dp → px."""
        return round(value * d)

    body_px = g.body_sp * 0.7 * d * font_scale
    small_px = g.small_sp * 0.7 * d * font_scale
    sender_px = g.sender_sp * 0.7 * d * font_scale
    date_px = g.date_sp * 0.7 * d * font_scale
    line_h = round(body_px * g.line_factor)
    small_h = round(small_px * 2.0)
    header_h, composer_h = dp(80), dp(64)
    view_top, view_bottom = header_h, height - composer_h
    view_h = view_bottom - view_top

    canvas_h = view_h + scroll + dp(4000)
    canvas = np.full((canvas_h, width, 3), c["bg"], np.uint8)
    y = dp(10)
    raw: list[TruthBubble] = []
    dates: list[Box] = []
    previous_outgoing: bool | None = None
    for i, msg in enumerate(messages):
        run_start = previous_outgoing is None or previous_outgoing != msg.outgoing
        if msg.date_before:
            # Dátum-pirula: kitöltött, lekerekített sáv középen.
            y += dp(6)
            tw = _text_width(msg.date_before, date_px)
            pill_h = round(date_px) + dp(14)
            pill: Box = ((width - tw) // 2 - dp(12), y, tw + dp(24), pill_h)
            rounded_rect(canvas, pill, pill_h // 2, c["date"])
            _put(canvas, msg.date_before, (width - tw) // 2,
                 y + (pill_h + round(date_px)) // 2, date_px, c["muted"])
            dates.append(pill)
            y += pill_h + dp(10)
            run_start = True
        incoming = not msg.outgoing
        avatar_space = dp(g.avatar) if group and incoming else 0
        max_w = width - dp(g.side) - dp(g.reserve) - avatar_space
        pad_x, pad_y = dp(g.pad_x), dp(g.pad_y)
        lines = _wrap(msg.lines, max_w - 2 * pad_x, body_px)
        widths = [_text_width(t, body_px) for t in lines]
        has_sender = group and incoming and msg.sender is not None
        if has_sender:
            widths.append(_text_width(f"Tag {msg.sender}", sender_px, bold=True))
        if msg.quote:
            widths.append(max(_text_width(msg.quote[0], small_px * 1.1, True),
                              _text_width(msg.quote[1], small_px * 1.1)) + dp(16))
        ticks_w = dp(17) if msg.outgoing else 0
        footer_w = _text_width(msg.time, small_px) + (dp(3) + ticks_w if msg.outgoing else 0)
        # Lábléc helye: WhatsApp – soron belül, ha elfér; Viber – kívül.
        inline = False
        if whatsapp:
            last_w = widths[len(lines) - 1] if lines else 0
            inline = last_w + dp(10) + footer_w <= max_w - 2 * pad_x
            widths.append(last_w + dp(10) + footer_w if inline else footer_w)
        inner_w = max(widths)
        if msg.attachment:
            inner_w = max(inner_w, round(max_w * 0.8) - 2 * pad_x)
        bw = min(max_w, inner_w + 2 * pad_x)
        h = pad_y
        if has_sender:
            h += round(sender_px * 1.9)
        quote_h = round(small_px * 1.1 * 1.9) * 2 + dp(10) if msg.quote else 0
        h += quote_h + (dp(6) if msg.quote else 0)
        att_h = dp(150) if msg.attachment else 0
        h += att_h + (dp(6) if msg.attachment else 0)
        h += line_h * len(lines) + pad_y
        if whatsapp and not inline:
            h += small_h
        bx = width - dp(g.side) - bw if msg.outgoing else dp(g.side) + avatar_space
        bubble: Box = (bx, y, bw, h)
        fill = c["out"] if msg.outgoing else c["in"]
        text_color = c["out_text"] if msg.outgoing else c["in_text"]
        rounded_rect(canvas, bubble, dp(g.radius), fill)
        if whatsapp and run_start:
            _tail(canvas, bubble, msg.outgoing, d, fill)
        truth = TruthBubble(bbox=bubble, direction="outgoing" if msg.outgoing else "incoming",
                            body_text=NEWLINE.join(lines), footer_text=msg.time)
        cy = y + pad_y
        if has_sender:
            color = SENDER_COLORS[(msg.sender or 0) % len(SENDER_COLORS)]
            truth.sender = _put(canvas, f"Tag {msg.sender}", bx + pad_x,
                                cy + round(sender_px * 1.35), sender_px, color, bold=True)
            truth.sender_text = f"Tag {msg.sender}"
            cy += round(sender_px * 1.9)
        if msg.quote:
            qbox: Box = (bx + dp(5), cy, bw - dp(10), quote_h)
            rounded_rect(canvas, qbox, dp(6), c["quote_out"] if msg.outgoing else c["quote_in"])
            cv2.rectangle(canvas, (qbox[0], qbox[1]), (qbox[0] + dp(4), qbox[1] + quote_h - 1),
                          c["quote_bar"], -1)
            qh = round(small_px * 1.1 * 1.9)
            _put(canvas, msg.quote[0], qbox[0] + dp(12), cy + dp(4) + round(qh * 0.75),
                 small_px * 1.1, c["quote_bar"], bold=True)
            _put(canvas, msg.quote[1], qbox[0] + dp(12), cy + dp(4) + qh + round(qh * 0.75),
                 small_px * 1.1, text_color)
            truth.quote = qbox
            truth.quote_text = msg.quote[0] + NEWLINE + msg.quote[1]
            cy += quote_h + dp(6)
        if msg.attachment:
            aw = bw - 2 * dp(3)
            abox: Box = (bx + dp(3), cy, aw, att_h)
            canvas[cy:cy + att_h, abox[0]:abox[0] + aw] = _photo(aw, att_h, seed + i)
            truth.attachment = abox
            cy += att_h + dp(6)
        baseline = cy
        for text in lines:
            baseline = cy + round(line_h * 0.72)
            _put(canvas, text, bx + pad_x, baseline, body_px, text_color)
            cy += line_h
        if whatsapp:
            # Soron belül: az utolsó sor alapvonalán; különben saját sorban.
            fy = baseline if inline else cy + round(small_h * 0.7)
            fx = bx + bw - pad_x - footer_w
            truth.footer = _footer(canvas, msg, fx, fy, small_px, c["muted"], c["tick"], d)
        else:
            # Viber: kívül, a túloldalon, a buborék aljához igazítva.
            fy = y + h - dp(4)
            fx = bx - dp(6) - footer_w if msg.outgoing else bx + bw + dp(6)
            truth.footer = _footer(canvas, msg, fx, fy, small_px, c["muted"], c["tick"], d)
        if group and incoming and not whatsapp:
            r = dp(14)
            center = (dp(8) + r, y + h - r)
            cv2.circle(canvas, center, r, SENDER_COLORS[(msg.sender or 0) % 4], -1, cv2.LINE_AA)
            truth.avatar = (center[0] - r, center[1] - r, 2 * r, 2 * r)
        y += h
        if whatsapp and msg.reaction is not None:
            rw, rh = dp(40), dp(24)
            rx = bx + bw - rw - dp(10) if msg.outgoing else bx + dp(10)
            ry = y - dp(6)
            # Háttérszínű gyűrű (a tapéta látszik át rajta), benne a pirula.
            rounded_rect(canvas, (rx - dp(2), ry - dp(2), rw + dp(4), rh + dp(4)),
                         rh // 2 + dp(2), c["bg"])
            rounded_rect(canvas, (rx, ry, rw, rh), rh // 2, c["reaction"])
            cv2.circle(canvas, (rx + dp(12), ry + rh // 2), dp(7), (40, 200, 250), -1,
                       cv2.LINE_AA)
            _put(canvas, str(msg.reaction), rx + dp(23), ry + rh // 2 + round(small_px / 2),
                 small_px, c["muted"])
            truth.reaction = (rx, ry, rw, rh)
            y += dp(20)
        truth.message_index = i
        raw.append(truth)
        nxt = messages[i + 1] if i + 1 < len(messages) else None
        y += dp(g.gap_same) if nxt is not None and nxt.outgoing == msg.outgoing \
            and not nxt.date_before else dp(g.gap_change)
        previous_outgoing = msg.outgoing

    # --- Képernyő összeállítása ------------------------------------------------
    screen = np.full((height, width, 3), c["bg"], np.uint8)
    if whatsapp:
        _draw_doodles(screen, c["doodle"], d)
    view = canvas[scroll:scroll + view_h]
    if whatsapp:
        # A tapéta a képernyőhöz rögzített: csak a festett (nem háttérszínű)
        # vásznat másoljuk rá, a többi helyen a minta látszik.
        painted = np.any(view != np.array(c["bg"], np.uint8), axis=2)
        screen[view_top:view_bottom][painted] = view[painted]
    else:
        screen[view_top:view_bottom] = view
    _draw_header(screen, c, d, font_scale, solid=whatsapp)
    _draw_composer(screen, c, d, view_bottom, floating=whatsapp)

    truth_screen = TruthScreen(theme=theme, header_bottom=view_top, composer_top=view_bottom)

    def to_screen(box: Box | None) -> Box | None:
        """Vászon-koordinátából képernyő-koordinátába, a nézetablakra vágva."""
        if box is None:
            return None
        x, yy, w, hh = box
        top = max(yy - scroll, 0) + view_top
        bottom = min(yy + hh - scroll, view_h) + view_top
        if bottom <= top:
            return None
        return (x, top, w, bottom - top)

    min_visible = dp(10)
    for tb in raw:
        x, yy, w, hh = tb.bbox
        top, bottom = yy - scroll, yy + hh - scroll
        if min(bottom, view_h) - max(top, 0) < min_visible:
            continue
        box = to_screen(tb.bbox)
        assert box is not None
        footer = _full(tb.footer, to_screen)
        if footer is not None and not whatsapp:
            # Viber: a buborék-befoglaló a látható teljes idővel együtt.
            fx, fy, fw, fh = footer
            x0, y0 = min(box[0], fx), min(box[1], fy)
            x1, y1 = max(box[0] + box[2], fx + fw), max(box[1] + box[3], fy + fh)
            box = (x0, y0, x1 - x0, y1 - y0)
        truth_screen.bubbles.append(TruthBubble(
            bbox=box, direction=tb.direction, partial_top=top < 0, partial_bottom=bottom > view_h,
            quote=to_screen(tb.quote), footer=footer, sender=_full(tb.sender, to_screen),
            reaction=to_screen(tb.reaction), attachment=to_screen(tb.attachment),
            avatar=_full(tb.avatar, to_screen), body_text=tb.body_text,
            sender_text=tb.sender_text, footer_text=tb.footer_text, quote_text=tb.quote_text,
            message_index=tb.message_index,
        ))
    truth_screen.date_separators = [b for b in (_full(x, to_screen) for x in dates) if b]
    return screen, truth_screen


def _tail(img: np.ndarray, bubble: Box, outgoing: bool, d: float,
          fill: tuple[int, int, int]) -> None:
    """A sorozat első buborékának „farka” (WhatsApp): hegyes felső sarok + háromszög."""
    r, t, tail_h = round(8 * d), round(7 * d), round(10 * d)
    x, y, w, _h = bubble
    if outgoing:
        x1 = x + w - 1
        cv2.rectangle(img, (x1 - r, y), (x1, y + r), fill, -1)
        pts = np.array([[x1, y], [x1 + t, y], [x1, y + tail_h]], np.int32)
    else:
        cv2.rectangle(img, (x, y), (x + r, y + r), fill, -1)
        pts = np.array([[x, y], [x - t, y], [x, y + tail_h]], np.int32)
    cv2.fillPoly(img, [pts], fill, cv2.LINE_AA)


def _footer(img: np.ndarray, msg: Message, x: int, baseline: int, px: float,
            color: tuple[int, int, int], tick: tuple[int, int, int], d: float) -> Box:
    """Idő (és kimenőnél két pipa) rajzolása; a teljes lábléc befoglalóját adja."""
    def dp(value: float) -> int:
        """Dp → px."""
        return round(value * d)

    box = _put(img, msg.time, x, baseline, px, color)
    if not msg.outgoing:
        return box
    px0 = box[0] + box[2] + dp(3)
    py0 = baseline - round(px * 0.45)
    thick = max(1, dp(1.4))
    for off in (0, dp(5)):
        pts = np.array([[px0 + off, py0], [px0 + off + dp(3), py0 + dp(4)],
                        [px0 + off + dp(10), py0 - dp(4)]], np.int32)
        cv2.polylines(img, [pts], False, tick, thick, cv2.LINE_AA)
    x1 = px0 + dp(17)
    y0 = min(box[1], py0 - dp(4) - thick)
    y1 = max(box[1] + box[3], py0 + dp(4) + thick)
    return (box[0], y0, x1 - box[0], y1 - y0)

def _draw_doodles(img: np.ndarray, color: tuple[int, int, int], d: float) -> None:
    """Determinisztikus, vékony vonalas „doodle” minta a teljes képernyőn."""
    rng = np.random.default_rng(1234)
    h, w = img.shape[:2]
    cell = round(34 * d)
    thick = max(1, round(1.3 * d))
    for cy in range(0, h + cell, cell):
        for cx in range(0, w + cell, cell):
            x = cx + int(rng.integers(0, cell // 2))
            y = cy + int(rng.integers(0, cell // 2))
            kind = int(rng.integers(0, 4))
            size = round(float(rng.uniform(4, 9)) * d)
            if kind == 0:
                cv2.circle(img, (x, y), size, color, thick, cv2.LINE_AA)
            elif kind == 1:
                cv2.rectangle(img, (x - size, y - size), (x + size, y + size), color, thick,
                              cv2.LINE_AA)
            elif kind == 2:
                pts = np.array([[x, y - size], [x + size, y + size], [x - size, y + size]],
                               np.int32)
                cv2.polylines(img, [pts], True, color, thick, cv2.LINE_AA)
            else:
                cv2.line(img, (x - size, y + size), (x + size, y - size), color, thick,
                         cv2.LINE_AA)


def _draw_header(img: np.ndarray, c: dict[str, tuple[int, int, int]], d: float,
                 font_scale: float, solid: bool) -> None:
    """Állapotsor és eszköztár; WhatsApp-nál tömör fejlécszínű sávon."""
    def dp(value: float) -> int:
        """Dp → px."""
        return round(value * d)

    if solid:
        img[:dp(80)] = c["header"]
    ink = c["header_text"]
    _put(img, "9:41", dp(16), dp(17), 12 * 0.7 * d, ink)
    for k in range(3):
        cv2.rectangle(img, (img.shape[1] - dp(20 + 14 * k), dp(8)),
                      (img.shape[1] - dp(10 + 14 * k), dp(17)), ink, -1)
    mid = dp(24 + 28)
    cv2.line(img, (dp(16), mid), (dp(32), mid), ink, max(1, dp(2)), cv2.LINE_AA)
    cv2.line(img, (dp(16), mid), (dp(23), mid - dp(7)), ink, max(1, dp(2)), cv2.LINE_AA)
    cv2.line(img, (dp(16), mid), (dp(23), mid + dp(7)), ink, max(1, dp(2)), cv2.LINE_AA)
    cv2.circle(img, (dp(64), mid), dp(20), (180, 140, 90), -1, cv2.LINE_AA)
    _put(img, "Kapcsolat", dp(92), mid + dp(2), 18 * 0.7 * d * min(font_scale, 1.15), ink,
         bold=True)
    for k in range(3):
        cv2.circle(img, (img.shape[1] - dp(24 + 40 * k), mid), dp(9), ink, max(1, dp(2)),
                   cv2.LINE_AA)


def _draw_composer(img: np.ndarray, c: dict[str, tuple[int, int, int]], d: float, top: int,
                   floating: bool) -> None:
    """Beviteli sáv: WhatsApp-nál lebegő mező és kerek gomb a tapétán."""
    def dp(value: float) -> int:
        """Dp → px."""
        return round(value * d)

    w = img.shape[1]
    if floating:
        rounded_rect(img, (dp(6), top + dp(8), w - dp(66), dp(48)), dp(24), c["field"])
        _put(img, "Üzenet" if base._TTF else "Uzenet", dp(52), top + dp(38), 16 * 0.7 * d,
             c["muted"])
        cv2.circle(img, (w - dp(30), top + dp(32)), dp(24), c["accent"], -1, cv2.LINE_AA)
        return
    rounded_rect(img, (dp(8), top + dp(12), w - dp(64), dp(40)), dp(20), c["field"])
    _put(img, "Uzenet", dp(24), top + dp(37), 16 * 0.7 * d, c["muted"])
    cv2.circle(img, (w - dp(28), top + dp(32)), dp(20), c["accent"], -1, cv2.LINE_AA)


def sample_messenger_conversation(app: str, seed: int, count: int = 14, group: bool = False,
                                  features: bool = True,
                                  hungarian: bool = False) -> list[Message]:
    """Determinisztikus üzenetsor az alkalmazás jellemzőivel.

    A Signal-generátor üzenetsorát használja; Vibernél a reakció nincs
    modellezve, ezért azt elhagyjuk; a dátumelválasztó szövege a
    alkalmazásra jellemző („Ma” / „Today” helyett rövid dátum marad).
    """
    msgs = base.sample_conversation(seed, count=count, group=group, features=features,
                                    hungarian=hungarian)
    if app == "viber":
        for msg in msgs:
            msg.reaction = None
    return msgs
