"""Gyanújelzések generatív OCR-kimenetre (M10, hallucináció-szűrés).

Cél:
    A generatív modell (VLM) nem csak téveszt, hanem szöveget is KITALÁLHAT:
    az M10 első próbáján a MiniCPM-OCR üres és csak emojit tartalmazó
    kivágásra értelmetlen szöveget adott, kétszer végtelen ismétlésbe esett,
    és a prompt szövegét is visszaírta. Ezek a jelzések a vizsgálót
    figyelmeztetik; a javaslatot nem törlik és nem javítják (a nyers kimenet
    bizonyítékként megmarad).

Jelzések:
    - ``truncated``: a kimenet a tokenkorlátnál megszakadt.
    - ``repetition``: ismétlődő sor vagy erősen tömöríthető (önismétlő) szöveg.
    - ``prompt_echo``: a kimenet a prompt egy darabját tartalmazza.
    - ``text_where_ocr_empty``: a hagyományos OCR üres, a modell mégis szöveget
      ad (az üres/emoji-kivágásnál ez volt a jellegzetes kitalálás).
    - ``much_longer_than_ocr``: a javaslat jóval hosszabb, mint az OCR-szöveg
      (a kitalált sorok jellemzője; a hagyományos OCR ritkán hagy ki ennyit).

Korlátozások:
    - Heurisztika, nem bizonyíték: a jelzés nélküli javaslat is lehet hibás, és
      a jelzett is lehet helyes. A döntés mindig a vizsgálóé.
"""

from __future__ import annotations

import re
import unicodedata
import zlib

#: Ennyi azonos (nem üres) sor felett ismétlésnek tekintjük a kimenetet.
REPEATED_LINE_LIMIT = 3

#: A tömörítési arány ez alatt önismétlést jelez (csak hosszabb szövegnél
#: értelmes: rövid szöveg nem tömöríthető jól).
COMPRESSION_RATIO_LIMIT = 0.25
COMPRESSION_MIN_CHARS = 120

#: A „jóval hosszabb” határ: a javaslat hossza > szorzó × OCR-hossz + ráhagyás.
#: A ráhagyás a rövid OCR-szövegnél (pl. 3 betűs csonk) a teljes sor
#: visszaolvasását még nem jelzi.
LONGER_FACTOR = 2.0
LONGER_SLACK = 20

#: A prompt-visszhang vizsgálatának ablakmérete (egymást követő szavak).
ECHO_WORDS = 3


def _words(text: str) -> list[str]:
    """Kisbetűs, ékezetmegtartó szavak (írásjelek nélkül)."""
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).lower())


def has_repetition(text: str) -> bool:
    """Igaz, ha a szöveg ismétlődő sorokat tartalmaz vagy erősen önismétlő."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    counts: dict[str, int] = {}
    for line in lines:
        counts[line] = counts.get(line, 0) + 1
    if counts and max(counts.values()) >= REPEATED_LINE_LIMIT:
        return True
    if len(text) >= COMPRESSION_MIN_CHARS:
        raw = text.encode("utf-8")
        # Az önismétlő szöveg (pl. ugyanaz a frázis sortörés nélkül) nagyon jól
        # tömöríthető; természetes buborékszöveg ennél jóval kevésbé.
        return len(zlib.compress(raw, 9)) / len(raw) < COMPRESSION_RATIO_LIMIT
    return False


def echoes_prompt(text: str, prompt: str) -> bool:
    """Igaz, ha a kimenetben a prompt legalább :data:`ECHO_WORDS` egymást követő szava szerepel."""
    prompt_words = _words(prompt)
    out = " " + " ".join(_words(text)) + " "
    for i in range(len(prompt_words) - ECHO_WORDS + 1):
        if " " + " ".join(prompt_words[i:i + ECHO_WORDS]) + " " in out:
            return True
    return False


def assess(text: str, *, truncated: bool, prompt: str, baseline_text: str | None) -> list[str]:
    """A kimenet gyanújelzései.

    Args:
        text: A modell nyers kimenete.
        truncated: A futtató a tokenkorlát miatt állt-e meg.
        prompt: A használt prompt (visszhang-ellenőrzéshez).
        baseline_text: A hagyományos OCR munkaváltozata (``None`` / üres, ha nincs).

    Returns:
        A jelzések rendezett listája (üres, ha nincs gyanú).
    """
    flags: list[str] = []
    if truncated:
        flags.append("truncated")
    if has_repetition(text):
        flags.append("repetition")
    if echoes_prompt(text, prompt):
        flags.append("prompt_echo")
    base = (baseline_text or "").strip()
    out = text.strip()
    if out and not base:
        flags.append("text_where_ocr_empty")
    elif base and len(out) > LONGER_FACTOR * len(base) + LONGER_SLACK:
        flags.append("much_longer_than_ocr")
    return sorted(flags)
