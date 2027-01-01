"""Hands that are worth a celebration, and the lines of the score graph."""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import timedelta

from .models import CasualHand, Hand, utcnow
from .scoring import mcr, orama, riichi, variants, zung_jung

FRESH = timedelta(seconds=90)                                        # for how long pages that show a table celebrate it
# From how many points on: a single pattern, or a whole hand.
GRAND = {"zung-jung": (120, 160), "mcr": (64, 88), "orama-108": (20, 40),
         "hong-kong": (8, 64), "sichuan": (99, 16), "taiwan": (16, 25), "filipino": (99, 14), "american": (50, 70)}
# How many points somebody gains or loses in a hand, from one tint of green or red to the next: see tint.
STEPS = {"zung-jung": (30, 90, 200, 400), "mcr": (20, 40, 70, 120), "riichi": (2000, 4000, 8000, 16_000), "orama-108": (30, 60, 100, 180),
         "hong-kong": (12, 24, 48, 96), "sichuan": (4, 8, 16, 32), "taiwan": (6, 12, 24, 40), "filipino": (8, 16, 24, 40), "american": (40, 60, 100, 160)}
PATTERNS = {"zung-jung": zung_jung.PATTERNS, "mcr": mcr.PATTERNS, "orama-108": orama.PATTERNS} | {key: game.PATTERNS for key, game in variants.GAMES.items()}


def big(ruleset: str, result: Mapping, value: int) -> str | None:
    """The pattern that makes a hand a big one, or "" if it's one for its points alone. None if it isn't.
    In Riichi these are the yakuman. Elsewhere GRAND decides; jokers and flowers don't make a hand big."""
    patterns = result.get("patterns", {})
    if result.get("winner") is None:
        return None
    if ruleset == "riichi":
        return next((key for key in patterns if key in riichi.YAKUMAN), "" if result.get("han", 0) >= riichi.MOST_HAN else None)
    single, whole = GRAND[ruleset]
    known = PATTERNS[ruleset]
    best = max((key for key in patterns if key in known and "joker" not in key and "flower" not in key), key=lambda key: known[key].points, default=None)
    if best and known[best].points >= single:
        return best
    return "" if value >= whole else None


def tint(change: int, ruleset: str) -> str:
    """The class of somebody's box in a hand, from gain1 and loss1 to the most vivid gain5 and loss5."""
    return f"{'gain' if change > 0 else 'loss'}{1 + sum(abs(change) >= n for n in STEPS[ruleset])}" if change else ""


def latest(ruleset: str, hands: Iterable[Hand | CasualHand]) -> Hand | CasualHand | None:
    """The big hand that was entered last, while it's fresh."""
    since = utcnow() - FRESH
    return max((hand for hand in hands if hand.created_at > since and big(ruleset, hand.result, hand.value) is not None), key=lambda hand: hand.id, default=None)


# ---- the score graph ------------------------------------------------------------------------------

WIDTH, HEIGHT, LEFT, RIGHT, TOP, BOTTOM = 340, 190, 44, 84, 12, 22
MOST_LINES = 8                                                       # as there are only that many colors that everyone can tell apart
APART = 13                                                           # between names at the ends of lines


@dataclass
class Line:
    name: str
    values: list[int]                                                # before the first hand and after each one
    points: str                                                      # for the drawing
    end: float                                                       # how high the line and its name end
    label: float


@dataclass(frozen=True)
class Graph:
    lines: list[Line]
    hands: int
    marks: list[tuple[int, float]] = field(default_factory=list)     # values beside the drawing, and how high they are
    width: int = WIDTH
    height: int = HEIGHT
    left: int = LEFT
    right: int = WIDTH - RIGHT
    top: int = TOP
    bottom: int = HEIGHT - BOTTOM


def graph(names: Mapping[Hashable, str], hands: Sequence[tuple[Sequence[Hashable], Sequence[int]]]) -> Graph | None:
    """How everyone's points went. `hands`: who sat at the table in each, and what they gained or lost. Nothing before the second hand."""
    if len(hands) < 2:
        return None
    played = {key: sum(key in seats for seats, _ in hands) for key in names}
    shown = sorted((key for key in names if played[key]), key=lambda key: -played[key])[:MOST_LINES]
    found = {key: [0] for key in names if key in shown}
    for seats, changes in hands:
        for key, values in found.items():
            values.append(values[-1] + (changes[list(seats).index(key)] if key in seats else 0))
    low, high = min(min(v) for v in found.values()), max(max(v) for v in found.values())
    step = _step(high - low)
    low, high = low // step * step, -(-high // step) * step
    if low == high:                                                  # nobody has won anything
        high += step

    def up(value: int) -> float:
        return round(TOP + (high - value) / (high - low) * (HEIGHT - TOP - BOTTOM), 1)
    across = (WIDTH - LEFT - RIGHT) / len(hands)
    lines = [Line(names[key], values, " ".join(f"{LEFT + n * across:.1f},{up(v)}" for n, v in enumerate(values)), up(values[-1]), 0) for key, values in found.items()]
    at = TOP - APART
    for line in sorted(lines, key=lambda line: line.end):            # no name on top of another
        at = line.label = max(line.end, at + APART)
    if (over := at - (HEIGHT - BOTTOM)) > 0:
        for line in lines:
            line.label -= over
        at = TOP + 0.0
        for line in sorted(lines, key=lambda line: line.label):
            at = line.label = max(line.label, at)
            at += APART
    return Graph(lines, len(hands), [(value, up(value)) for value in range(low, high + 1, step)])


def _step(span: int) -> int:
    """Between the values beside it: 1, 2 or 5 with zeros, so that there are at most five of them."""
    size = 1
    while True:
        for n in (1, 2, 5):
            if span <= n * size * 3:
                return n * size
        size *= 10
