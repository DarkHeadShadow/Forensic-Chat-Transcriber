"""OCR-pontossági mérőszámok (CER, WER) és hibakategóriák.

Cél:
    A plan.md 10. és 14. szakasza: CER/WER Unicode NFC normalizálással, a
    nyers és a normalizált eredmény külön; a jelentésben a hibák konkrét
    kategóriája (ékezet, szám, írásjel, kis-/nagybetű, kihagyás, betoldás),
    nem csak átlag; számláló és nevező.

Definíciók:
    - CER = karakter-szerkesztési távolság / referencia hossza (NFC).
    - WER = szó-szerkesztési távolság / referencia szószáma.
    - „Normalizált” összevetés: NFC + szóközök egyesítése + gondolatjel- és
      idézőjel-változatok egységesítése; a kis-/nagybetűt és az ékezetet NEM
      normalizáljuk (forenzikailag lényeges eltérések).
    - Ékezet-pontosság: a referencia ékezetes betűi közül hány pontosan
      ugyanaz a hipotézis megfelelő (igazított) helyén.

Korlátozások:
    A szerkesztési távolság O(n·m) dinamikus programozással számol; az OCR-
    régiók rövidek (néhány száz karakter), így ez elegendő.
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from dataclasses import dataclass, field

#: A gondolatjel/kötőjel és idézőjel változatai a normalizált összevetéshez.
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = {ord(c): '"' for c in "“”„«»"} | {
    ord(c): "'" for c in "‘’‚"}


def nfc(text: str) -> str:
    """Unicode NFC normalizálás (az ő/ű összetett és előre komponált alakjai egyezzenek)."""
    return unicodedata.normalize("NFC", text)


def normalize(text: str) -> str:
    """Normalizált alak: NFC, egységes szóköz, gondolatjel és idézőjel.

    A kis-/nagybetű és az ékezet megmarad.
    """
    return " ".join(nfc(text).translate(_DASHES).translate(_QUOTES).split())


def strip_accents(char: str) -> str:
    """Egy karakter ékezet nélküli alapbetűje (pl. ``ő`` → ``o``)."""
    decomposed = unicodedata.normalize("NFD", char)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def is_accented(char: str) -> bool:
    """Igaz, ha a karakter ékezetes betű."""
    return char.isalpha() and strip_accents(char) != char


def align(ref: list[str], hyp: list[str]) -> list[tuple[str | None, str | None]]:
    """Szerkesztési távolság szerinti igazítás (helyettesítés/kihagyás/betoldás).

    Args:
        ref: Referencia elemek (karakterek vagy szavak).
        hyp: Hipotézis elemek.

    Returns:
        Párok: (ref, hyp); kihagyásnál ``(r, None)``, betoldásnál ``(None, h)``.
    """
    n, m = len(ref), len(hyp)
    dist = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dist[i][0] = i
    for j in range(m + 1):
        dist[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dist[i][j] = min(dist[i - 1][j] + 1, dist[i][j - 1] + 1, dist[i - 1][j - 1] + cost)
    pairs: list[tuple[str | None, str | None]] = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dist[i][j] == dist[i - 1][j - 1] + (ref[i - 1] != hyp[j - 1]):
            pairs.append((ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i > 0 and dist[i][j] == dist[i - 1][j] + 1:
            pairs.append((ref[i - 1], None))
            i -= 1
        else:
            pairs.append((None, hyp[j - 1]))
            j -= 1
    return pairs[::-1]


def _category(ref: str, hyp: str) -> str:
    """Egy karakter-helyettesítés kategóriája."""
    if strip_accents(ref) == strip_accents(hyp):
        return "accent"
    if ref.lower() == hyp.lower() or strip_accents(ref).lower() == strip_accents(hyp).lower():
        return "case"
    if ref.isdigit() or hyp.isdigit():
        return "digit"
    if not ref.isalnum() or not hyp.isalnum():
        return "punctuation"
    return "letter"


@dataclass
class TextScore:
    """Összesíthető szövegpontossági mérés (számláló + nevező)."""

    samples: int = 0
    chars: int = 0
    char_errors: int = 0
    words: int = 0
    word_errors: int = 0
    accented: int = 0
    accented_correct: int = 0
    empty_expected: int = 0
    empty_violations: int = 0
    exact: int = 0
    categories: Counter[str] = field(default_factory=Counter)

    @property
    def cer(self) -> float:
        """Karakterhiba-arány."""
        return self.char_errors / self.chars if self.chars else 0.0

    @property
    def wer(self) -> float:
        """Szóhiba-arány."""
        return self.word_errors / self.words if self.words else 0.0

    def add(self, other: TextScore) -> None:
        """Hozzáad egy másik mérést."""
        self.samples += other.samples
        self.chars += other.chars
        self.char_errors += other.char_errors
        self.words += other.words
        self.word_errors += other.word_errors
        self.accented += other.accented
        self.accented_correct += other.accented_correct
        self.empty_expected += other.empty_expected
        self.empty_violations += other.empty_violations
        self.exact += other.exact
        self.categories.update(other.categories)

    def to_dict(self) -> dict[str, object]:
        """Jelentéshez: számlálók, nevezők és arányok."""
        return {
            "samples": self.samples, "exact_match": self.exact,
            "chars": self.chars, "char_errors": self.char_errors, "cer": round(self.cer, 4),
            "words": self.words, "word_errors": self.word_errors, "wer": round(self.wer, 4),
            "accented": self.accented, "accented_correct": self.accented_correct,
            "empty_expected": self.empty_expected, "empty_violations": self.empty_violations,
            "categories": dict(sorted(self.categories.items())),
        }


def score_text(reference: str, hypothesis: str, normalized: bool = False) -> TextScore:
    """Egy minta pontossága.

    Args:
        reference: A ground truth szöveg.
        hypothesis: Az OCR eredménye.
        normalized: Igaz esetén a :func:`normalize` szerinti összevetés,
            különben csak NFC (nyers).

    Returns:
        A minta mérése.
    """
    prep = normalize if normalized else nfc
    ref, hyp = prep(reference), prep(hypothesis)
    score = TextScore(samples=1)
    if not ref.strip():
        # Üres elvárt eredmény (pl. emoji-only vagy üres buborék): a hiba
        # minden kitalált nem-szóköz karakter; külön számoljuk, nem rejtjük el.
        score.empty_expected = 1
        score.empty_violations = int(bool(hyp.strip()))
        score.exact = int(not hyp.strip())
        score.categories["invented_text"] += len(hyp.strip())
        return score
    pairs = align(list(ref), list(hyp))
    score.chars = len(ref)
    score.exact = int(ref == hyp)
    for r, h in pairs:
        if r is not None and is_accented(r):
            score.accented += 1
            score.accented_correct += int(r == h)
        if r == h:
            continue
        score.char_errors += 1
        if r is None:
            score.categories["insertion"] += 1
        elif h is None:
            score.categories["deletion"] += 1
        else:
            score.categories[_category(r, h)] += 1
    ref_words, hyp_words = ref.split(), hyp.split()
    score.words = len(ref_words)
    score.word_errors = sum(1 for r, h in align(ref_words, hyp_words) if r != h)
    return score
