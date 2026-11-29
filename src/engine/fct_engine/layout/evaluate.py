"""Layout-felismerés mérése annotált mintákon (ground truth).

Cél:
    A plan.md 9. szakasza (M3 elfogadás): „annotált fixture-ökön bbox/irány
    mérés”. A modul a felismert buborékokat IoU alapján párosítja a
    ground truth buborékokkal, és számlálót + nevezőt ad (plan.md 10.: ne
    csak átlagot közölj, a hiányzó eseteket se rejtsd el a nevezőből).

Mérőszámok:
    - buborék: TP / FP / FN, átlagos IoU a párokon;
    - irány: helyes / párosított;
    - csonkoltság: mindkét jelző helyes / párosított;
    - alrégiók (idézet, lábléc, feladó, reakció, csatolmány, avatar):
      TP / FP / FN a párosított buborékokon belül, IoU ≥ küszöb.

Korlátozások:
    A párosítás mohó (legnagyobb IoU előre); sűrű, átfedő jelöltek esetén
    az optimális párosítás ettől eltérhet, buborékoknál ez nem jellemző.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from fct_engine.layout.model import Box, FrameLayout

#: Az alrégió-fajták, amelyeket mérünk.
SUBREGIONS = ("quote", "footer", "sender", "reaction", "attachment", "avatar")


class TruthBubbleLike(Protocol):
    """A ground truth buborék elvárt mezői (strukturális típus)."""

    bbox: Box
    direction: str
    partial_top: bool
    partial_bottom: bool
    quote: Box | None
    footer: Box | None
    sender: Box | None
    reaction: Box | None
    attachment: Box | None
    avatar: Box | None


def iou(a: Box, b: Box) -> float:
    """Két bbox metszet / unió aránya (0–1)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Count:
    """TP / FP / FN számláló."""

    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: Count) -> None:
        """Hozzáadja a másik számlálót."""
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn

    @property
    def precision(self) -> float:
        """Pontosság (TP / (TP + FP)); üres esetben 1."""
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        """Felidézés (TP / (TP + FN)); üres esetben 1."""
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0


@dataclass
class LayoutScore:
    """Összesíthető layout-mérés."""

    bubbles: Count = field(default_factory=Count)
    iou_sum: float = 0.0
    iou_min: float = 1.0
    direction_correct: int = 0
    partial_correct: int = 0
    subregions: dict[str, Count] = field(
        default_factory=lambda: {name: Count() for name in SUBREGIONS}
    )
    screens: int = 0

    @property
    def mean_iou(self) -> float:
        """Átlagos IoU a párosított buborékokon."""
        return self.iou_sum / self.bubbles.tp if self.bubbles.tp else 0.0

    def add(self, other: LayoutScore) -> None:
        """Hozzáadja egy másik mérés eredményét."""
        self.bubbles.add(other.bubbles)
        self.iou_sum += other.iou_sum
        self.iou_min = min(self.iou_min, other.iou_min)
        self.direction_correct += other.direction_correct
        self.partial_correct += other.partial_correct
        for name in SUBREGIONS:
            self.subregions[name].add(other.subregions[name])
        self.screens += other.screens

    def to_dict(self) -> dict[str, object]:
        """Számlálók és nevezők jelentéshez (plan.md 10.)."""
        tp = self.bubbles.tp
        return {
            "screens": self.screens,
            "bubbles": {"tp": tp, "fp": self.bubbles.fp, "fn": self.bubbles.fn,
                        "mean_iou": round(self.mean_iou, 4), "min_iou": round(self.iou_min, 4)},
            "direction": {"correct": self.direction_correct, "of": tp},
            "partial": {"correct": self.partial_correct, "of": tp},
            "subregions": {k: {"tp": c.tp, "fp": c.fp, "fn": c.fn}
                           for k, c in self.subregions.items()},
        }


def evaluate(pred: FrameLayout, truth: list[TruthBubbleLike],
             match_iou: float = 0.5) -> LayoutScore:
    """Egy képkocka felismerésének összevetése a ground truth-szal.

    Args:
        pred: A felismerés eredménye.
        truth: A ground truth buborékok.
        match_iou: A párosítás (és az alrégiók elfogadásának) IoU-küszöbe.

    Returns:
        A mérés (összesíthető).
    """
    score = LayoutScore(screens=1)
    pairs = sorted(
        ((iou(p.bbox, t.bbox), pi, ti) for pi, p in enumerate(pred.bubbles)
         for ti, t in enumerate(truth)),
        reverse=True,
    )
    used_p: set[int] = set()
    used_t: set[int] = set()
    matches: list[tuple[int, int, float]] = []
    for value, pi, ti in pairs:
        if value < match_iou or pi in used_p or ti in used_t:
            continue
        used_p.add(pi)
        used_t.add(ti)
        matches.append((pi, ti, value))
    score.bubbles = Count(tp=len(matches), fp=len(pred.bubbles) - len(matches),
                          fn=len(truth) - len(matches))
    for pi, ti, value in matches:
        p, t = pred.bubbles[pi], truth[ti]
        score.iou_sum += value
        score.iou_min = min(score.iou_min, value)
        score.direction_correct += int(p.direction == t.direction)
        score.partial_correct += int(p.partial_top == t.partial_top
                                     and p.partial_bottom == t.partial_bottom)
        for name in SUBREGIONS:
            pb: Box | None = getattr(p, name)
            tb: Box | None = getattr(t, name)
            counter = score.subregions[name]
            if pb is not None and tb is not None and iou(pb, tb) >= match_iou:
                counter.tp += 1
            else:
                counter.fp += int(pb is not None)
                counter.fn += int(tb is not None)
    return score
