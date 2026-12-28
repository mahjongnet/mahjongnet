"""Yaku and fu from the tiles themselves. static/riichi_tiles.js does the same on the phone, and tests compare them.

Tiles are written as in tiles.py.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

from ..errors import ScoreError
from ..lang import tr
from .riichi import ALONE, BONUS, PATTERNS, YAKUMAN, base, han_of
from .tiles import DRAGON, ENDS, HONOR, NUMBER, Set, _melds, _sets, check_alone, read  # noqa: F401  (read is for riichi.py)

FIVES = {NUMBER[t] for t in ("5m", "5p", "5s")}
GREEN = {NUMBER[t] for t in ("2s", "3s", "4s", "6s", "8s", "6z")}


def _about_tiles(tiles: set[int]) -> dict[str, int]:
    """Yaku that only depend on which tiles there are. All of them ends: that's for hands without sequences."""
    suits, honors = {i // 9 for i in tiles if i < HONOR}, any(i >= HONOR for i in tiles)
    found = {}
    if tiles <= GREEN:
        found["all-green"] = 1
    if not suits:
        found["all-honors"] = 1
    elif len(suits) == 1:
        found["half-flush" if honors else "full-flush"] = 1
    if not any(i in ENDS for i in tiles):
        found["all-simples"] = 1
    elif all(i in ENDS for i in tiles) and suits:
        found["terminals-and-honors" if honors else "all-terminals"] = 1
    return found


def _regular(pair: int, sets: Sequence[Set], wind: int, table: int) -> dict[str, int]:
    """Yaku of four sets and a pair, but for those that depend on the wait or on being concealed."""
    found = _about_tiles({i for s in sets for i in s.tiles} | {pair})
    runs, solid = [s.tile for s in sets if s.kind == "sequence"], [s for s in sets if s.kind != "sequence"]
    triplets = {s.tile for s in solid}
    dragons, winds = sum(i >= DRAGON for i in triplets), sum(HONOR <= i < DRAGON for i in triplets)
    if dragons == 3:
        found["big-dragons"] = 1
    elif dragons:
        found["dragon-triplet"] = dragons
        if dragons == 2 and pair >= DRAGON:
            found["little-dragons"] = 1
    if winds == 4:
        found["big-winds"] = 1
    elif winds == 3 and HONOR <= pair < DRAGON:
        found["little-winds"] = 1
    found["seat-wind"], found["round-wind"] = int(wind in triplets), int(table in triplets)
    if not runs:
        found["all-triplets"] = 1
    if (quads := sum(s.kind == "kong" for s in solid)) >= 3:
        found["four-quads" if quads == 4 else "three-quads"] = 1
    if (hidden := sum(s.concealed for s in solid)) >= 3:
        found["four-concealed" if hidden == 4 else "three-concealed"] = 1
    if any(all(n + suit in runs for suit in (0, 9, 18)) for n in range(7)):
        found["triple-sequence"] = 1
    if any(all(n + suit in triplets for suit in (0, 9, 18)) for n in range(9)):
        found["triple-triplet"] = 1
    if any(all(suit + n in runs for n in (0, 3, 6)) for suit in (0, 9, 18)):
        found["straight"] = 1
    if runs and pair in ENDS and all(any(i in ENDS for i in s.tiles) for s in sets):
        found["half-outside" if pair >= HONOR or any(i >= HONOR for i in triplets) else "full-outside"] = 1
    return found


def _fu(pair: int, sets: Sequence[Set], wind: int, table: int, narrow: bool, closed: bool, self_draw: bool) -> int:
    """`narrow`: an edge, closed or pair wait."""
    fu = 20 + (2 if self_draw else 10 if closed else 0) + (2 if narrow else 0) + (2 if pair >= DRAGON or pair in (wind, table) else 0)
    for s in sets:
        if s.kind != "sequence":
            fu += (2 if s.kind == "triplet" else 8) * (2 if s.tile in ENDS else 1) * (2 if s.concealed else 1)
    return max(30, -(-fu // 10) * 10)                                # only a pinfu has 20


def patterns(tiles: Mapping, wind: int, table: int, self_draw: bool, declared: bool, lucky: Iterable[str] = ()) -> tuple[dict[str, int], int]:
    """The yaku of a hand from `read`, arranged for the most points, and its fu. The winds are from 0 for east.

    `declared`: the winner had declared riichi. `lucky` are the patterns that tiles don't show, with one "dora" or "red-five" for each.
    """
    hand, melds, win = [NUMBER[tile] for tile in tiles["hand"]], _melds(tiles["melds"]), NUMBER[tiles["win"]]
    counts, wind, table = [hand.count(i) for i in range(34)], HONOR + wind, HONOR + table
    closed, luck = all(m.concealed for m in melds), Counter(lucky)
    if declared and not closed:
        raise ScoreError(tr("Whoever declared riichi can't have open sets."))
    if not declared and (key := next((key for key in ("double-riichi", "ippatsu") if luck[key]), None)):
        raise ScoreError(tr("{name} needs a winner who declared riichi.", name=tr(PATTERNS[key].name)))
    if luck["after-a-quad"] and not any(m.kind == "kong" for m in melds):
        raise ScoreError(tr("{name} needs a kong.", name=tr(PATTERNS["after-a-quad"].name)))
    if luck["robbing-a-quad"]:
        check_alone(tiles, PATTERNS["robbing-a-quad"].name)
    if luck["red-five"] > len({i // 9 for i in (*hand, *(i for m in melds for i in m.tiles)) if i in FIVES}):
        raise ScoreError(tr("There can't be that many red fives: only one 5 of each suit is red."))
    for key in luck:
        if PATTERNS[key].win and (PATTERNS[key].win == "self-draw") != self_draw or not PATTERNS[key].opened and not closed:
            raise ScoreError(tr("{name} doesn't go with how this hand was won.", name=tr(PATTERNS[key].name)))
        if key.startswith("blessing") and (melds or declared):
            raise ScoreError(tr("{name} doesn't go with how this hand was won.", name=tr(PATTERNS[key].name)))
    always = {key: min(n, PATTERNS[key].most) for key, n in luck.items()}
    if declared and "double-riichi" not in luck:
        always["riichi"] = 1
    if closed and self_draw:
        always["fully-concealed"] = 1
    if not closed:
        always["open-hand"] = 1

    ways: list[tuple[dict[str, int], int]] = []
    if not melds and all(counts[i] for i in ENDS):
        ways.append(({"thirteen-orphans": 1}, 30))
    if not melds and all(n in (0, 2) for n in counts):
        ways.append(({"seven-pairs": 1} | _about_tiles(set(hand)), 25))
    suit = win // 9 * 9
    gates = not melds and win < HONOR and all(n >= m for n, m in zip(counts[suit:suit + 9], (3, 1, 1, 1, 1, 1, 1, 1, 3))) and sum(counts[suit:suit + 9]) == 14
    for pair in range(34):
        if counts[pair] < 2:
            continue
        counts[pair] -= 2
        for sets in list(_sets(counts)):
            for place in ([-1] if pair == win else []) + [n for n, s in enumerate(sets) if win in s.tiles and s not in sets[:n]]:
                made, narrow, wide = [*sets, *melds], place == -1, False                              # which of them the winning tile completed
                if place >= 0 and sets[place].kind == "sequence":
                    at, low = win - sets[place].tile, sets[place].tile % 9
                    narrow = at == 1 or (at, low) in ((2, 0), (0, 6))
                    wide = not narrow
                elif place >= 0 and not self_draw:
                    made[place] = Set("triplet", win, False)         # somebody else's tile completed it
                found = _regular(pair, made, wind, table)
                fu = _fu(pair, made, wind, table, narrow, closed, self_draw)
                if gates:
                    found["nine-gates"] = 1
                if closed:
                    runs = Counter(s.tile for s in made if s.kind == "sequence")
                    if doubles := sum(n // 2 for n in runs.values()):
                        found["twice-double-sequence" if doubles == 2 else "double-sequence"] = 1
                    if wide and sum(runs.values()) == 4 and pair < DRAGON and pair not in (wind, table):
                        found["pinfu"], fu = 1, 20 if self_draw else 30
                ways.append((found, fu))
        counts[pair] += 2
    if not ways:
        raise ScoreError(tr("These tiles aren't a winning hand."))
    best, fu = max((_settled({**found, **always}, fu) for found, fu in ways), key=lambda way: _worth(*way))
    if not any(key != "open-hand" and key not in BONUS for key in best):
        raise ScoreError(tr("A hand needs at least one yaku to win. Dora aren't one."))
    return best, fu


def _settled(found: Mapping[str, int], fu: int) -> tuple[dict[str, int], int]:
    """Without what doesn't count beside a yakuman, or beside Renhou if that's worth more."""
    kept = {key: found[key] for key in PATTERNS if found.get(key)}
    if yakuman := next((key for key in YAKUMAN if key in kept), None):
        return {key: 1 for key in PATTERNS if key == yakuman or key == "open-hand" and key in kept}, fu
    if ALONE in kept:
        others = {key: n for key, n in kept.items() if key != ALONE}
        yaku = any(key != "open-hand" and key not in BONUS for key in others)
        return (others, fu) if yaku and base(han_of(others), fu) > base(han_of({ALONE: 1}), fu) else ({ALONE: 1}, fu)
    return kept, fu


def _worth(found: Mapping[str, int], fu: int) -> tuple:
    han = han_of(found)
    return base(han, fu), han, fu, ",".join(sorted(found))
