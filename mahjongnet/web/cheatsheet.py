"""The lists of what counts in each ruleset, at /patterns."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..lang import later, tr
from ..scoring import examples, mcr, mcr_examples, orama, orama_examples, riichi, riichi_examples, variants, zung_jung

RIICHI = {
    "riichi": later("Their hand was concealed and needed one more tile. They said so, and bet 1000 points."),
}


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    points: str
    note: str = ""
    local: str = ""                                                  # what a Japanese name means
    marks: list[str] = field(default_factory=list)
    beside: list[str] = field(default_factory=list)                  # what doesn't count beside it, as it's always there too
    tiles: list[tuple[list[str], bool]] = field(default_factory=list)


def _row(ruleset: str, p) -> Row:
    from .deps import pattern_label
    points, local, marks, beside = pattern_label(ruleset, p), "", [], []
    if ruleset in variants.GAMES:
        notes, tiles = {p.key: p.note}, {p.key: p.example}
        if p.flower:
            marks = [tr("only with flowers")]
    else:
        about = {"zung-jung": examples, "riichi": riichi_examples, "orama-108": orama_examples, "mcr": mcr_examples}[ruleset]
        notes, tiles = about.NOTES, about.EXAMPLES
    if ruleset == "orama-108":
        notes, tiles = notes | about.BONUS_NOTES, tiles | about.BONUS_EXAMPLES
    elif ruleset == "riichi":
        notes, local = notes | RIICHI, about.LOCAL.get(p.key, "")
        points = points or tr("Yakuman")
        if not p.opened:
            marks = [tr("only concealed")]
    elif ruleset == "mcr":
        beside = [tr(mcr.PATTERNS[key].name) for key in p.without.split()]
    if p.win and "self-drawn" not in p.key and p.key != "zimo":
        marks.append(tr("only self-drawn") if p.win == "self-draw" else tr("only with a discard"))
    if getattr(p, "most", 1) > 1 or p.key == "value-honor":
        points = tr("{n} each", n=points)
    return Row(p.key, tr(p.name), points, tr(notes.get(p.key, "")) if notes.get(p.key) else "", tr(local) if local else "", marks, beside, examples.example(p.key, tiles))


def groups(ruleset: str) -> list[tuple[str, list[Row]]]:
    from .deps import pattern_groups
    if ruleset == "riichi":
        found = [(name, [*([riichi.PATTERNS["riichi"]] if name == riichi.LUCKY_GROUP else []), *patterns]) for name, patterns in riichi.SORTS["category"].items()]
        found.append((later("Bonus tiles"), [riichi.PATTERNS[key] for key in riichi.BONUS]))
    elif ruleset == "orama-108":
        found = [(name, [*([orama.PATTERNS["self-drawn"]] if name == "How it was won" else []), *patterns]) for name, patterns in pattern_groups(ruleset)]
        found.append((later("Jokers and flowers"), [p for p in orama.PATTERNS.values() if p.key in orama_examples.BONUS_NOTES and p.key != "self-drawn"]))
    elif ruleset == "mcr":
        found = [(name, [*patterns, *([mcr.PATTERNS["self-drawn"]] if name == "1 to 4 points" else [])]) for name, patterns in pattern_groups(ruleset)]
        found = found[1:] + found[:1]
    else:
        found = pattern_groups(ruleset)
    return [(tr(name), [_row(ruleset, p) for p in patterns]) for name, patterns in found]


def intro(ruleset: str) -> list[str]:
    """What to know before reading the list."""
    if ruleset in variants.GAMES:
        return [tr(text, **values) for text, values in variants.GAMES[ruleset].intro]
    if ruleset == "zung-jung":
        return [tr("The points of all the patterns in the winner's hand are added up. A hand without any is worth 1 point."),
                tr("More than {n} points only count if a single pattern gives them. Some clubs never count more than {n}.", n=zung_jung.LIMIT)]
    if ruleset == "mcr":
        return [tr("The points of all the patterns in the winner's hand are added up. A hand needs at least {n} to win, without its flowers.", n=mcr.MINIMUM),
                tr("A pattern that another one always has with it doesn't count again.")]
    if ruleset == "riichi":
        return [tr("The numbers are han. A hand needs at least one yaku to win, and dora aren't one."),
                tr("Where there are two numbers, the second is for a hand with open sets. A yakuman counts alone.")]
    return [tr("The points of all the patterns in the winner's hand are added up, and then turned into a score."),
            tr("After a win with ZI-MO (self-drawn), the score is the points times {n}.", n=orama.SELF_DRAW),
            tr("After a win with HU (on a discard), the score is the points times {n}, and those who didn't discard the tile get the winner's points as their score.", n=orama.DISCARD),
            tr("Every KANG gives its owner {closed} points if it's concealed and {open} if it's open, also if they don't win.", closed=orama.CLOSED_KONG, open=orama.OPEN_KONG),
            tr("Where there are two numbers, the second is for a hand without jokers.")]
