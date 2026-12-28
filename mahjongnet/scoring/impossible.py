"""Combinations of patterns that no hand can have, beyond the pairs that each ruleset's table rules out.

tools/impossible.js found them by going through every hand. static/impossible.js does the same on the phone.
What isn't a pattern but matters too is a fact: it starts with @.
"""
import json
import re
from collections.abc import Iterable, Mapping
from functools import cache
from pathlib import Path

from ..lang import later, tr
from ..errors import ScoreError

STATIC = Path(__file__).parent.parent / "static"
FACTS = {
    "@self": later("self-drawn"), "@discard": later("won on another player's tile"), "@east": later("the winner is East"),
    "@declared": later("declared riichi"), "@same": later("own wind is also the table's"), "@apart": later("own wind isn't the table's"),
}


@cache
def _sets(ruleset: str) -> list[tuple[tuple[str, int], ...]]:
    text = (STATIC / f"impossible_{ruleset.replace('-', '_')}.js").read_text(encoding="utf-8")
    data = json.loads(re.search(r"^const IMPOSSIBLE = (.*);$", text, re.M)[1])
    names = [(name, int(times or 1)) for name, _, times in (name.partition("*") for name in data["names"])]
    return [tuple(names[int(n)] for n in one.split()) for one in data["sets"].split(",")]


def facts(self_draw: bool, wind: int | None = None, table: int | None = None, declared: bool = False) -> set[str]:
    """`wind`: the winner's, 0 is East. `table`: the table's."""
    found = {"@self" if self_draw else "@discard"}
    if declared:
        found.add("@declared")
    if wind == 0:
        found.add("@east")
    if None not in (wind, table):
        found.add("@same" if wind == table else "@apart")
    return found


def find(ruleset: str, chosen: Mapping[str, int], known: Iterable[str]) -> tuple[str, ...]:
    """The first combination in the hand that can't be, or nothing."""
    have = {**chosen, **{fact: 1 for fact in known}}
    return next((tuple(name for name, _ in one) for one in _sets(ruleset) if all(have.get(name, 0) >= n for name, n in one)), ())


def check(ruleset: str, patterns: Mapping, chosen: Mapping[str, int], known: Iterable[str]) -> None:
    if found := find(ruleset, chosen, known):
        names = [tr(FACTS[name]) if name in FACTS else tr(patterns[name].name) for name in found]
        if len(names) == 2 and not any(name in FACTS for name in found):
            raise ScoreError(tr("{a} and {b} can't be counted together.", a=names[0], b=names[1]))
        raise ScoreError(tr("No hand can have all of these: {names}.", names=", ".join(names)))
