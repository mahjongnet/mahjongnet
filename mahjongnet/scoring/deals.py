"""Whose deal it is in each hand at a table. A state is what has to be known about the hands before one.

`deals`: how often the deal has passed. The seat that deals is `deals % 4`, and the round's wind changes after every four.
In Riichi there are also the counters and riichi bets on the table, and `same`: see riichi.after. static/riichi.js does the same.
The rulesets of variants.py have their own, too: see `after` there.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from . import riichi, variants

START = {"deals": 0}


def states(ruleset: str, results: Iterable[Mapping]) -> list[dict]:
    """The state before each hand, and at the end the one for the next hand."""
    game = variants.GAMES.get(ruleset)
    after = game.after if game else riichi.after if ruleset == "riichi" else lambda state, result: {"deals": state["deals"] + 1}
    found = [game.start if game else riichi.START if ruleset == "riichi" else START]
    for result in results:
        found.append(after(found[-1], result))
    return found
