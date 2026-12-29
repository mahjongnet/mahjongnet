"""MCR patterns from the tiles themselves. static/mcr_tiles.js does the same on the phone, and tests compare them.

Tiles are written as in tiles.py.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from itertools import combinations, permutations

from ..errors import ScoreError
from ..lang import tr
from .mcr import IMPLIED, PATTERNS
from .tiles import DRAGON, ENDS, HONOR, NUMBER, TILES, Set, _melds, _sets, check_alone, read, read_flowers  # noqa: F401  (the last two are for mcr.py)

GREEN = {NUMBER[t] for t in ("2s", "3s", "4s", "6s", "8s", "6z")}
REVERSIBLE = {NUMBER[t] for t in ("1p", "2p", "3p", "4p", "5p", "8p", "9p", "2s", "4s", "5s", "6s", "8s", "9s", "5z")}
KNITTED = [frozenset(9 * suit + start + 3 * i for suit, start in enumerate(starts) for i in range(3)) for starts in permutations(range(3))]
RANGES = {"upper-tiles": (6, 8), "middle-tiles": (3, 5), "lower-tiles": (0, 2), "upper-four": (5, 8), "lower-four": (0, 3)}


def _about_tiles(counts: Sequence[int], kongs: set[int]) -> Counter:
    """Patterns that only depend on which tiles there are. `counts` is with the melds."""
    tiles, found = [i for i in range(34) if counts[i]], Counter()
    suits, honors = {i // 9 for i in tiles if i < HONOR}, any(i >= HONOR for i in tiles)
    if GREEN.issuperset(tiles):
        found["all-green"] = 1
    if REVERSIBLE.issuperset(tiles):
        found["reversible-tiles"] = 1
    if not suits:
        found["all-honors"] = 1
    elif len(suits) == 1:
        found["half-flush" if honors else "full-flush"] = 1
    elif len(suits) == 2:
        found["one-voided-suit"] = 1
    if all(i in ENDS for i in tiles):
        found["all-terminals-and-honors" if honors else "all-terminals"] = 1
    if not honors:
        found["no-honors"] = 1
        for key, (low, high) in RANGES.items():
            if all(low <= i % 9 <= high for i in tiles):
                found[key] = 1
    if not any(i in ENDS for i in tiles):
        found["all-simples"] = 1
    if len(suits) == 3 and any(HONOR <= i < DRAGON for i in tiles) and any(i >= DRAGON for i in tiles):
        found["all-types"] = 1
    found["tile-hog"] = sum(counts[i] == 4 and i not in kongs for i in range(HONOR))
    return found


def _shifted(tiles: Sequence[int], steps: Iterable[int]) -> bool:
    """In one suit, each as far from the one before."""
    order = sorted(tiles)
    return order[0] // 9 == order[-1] // 9 and any(all(b - a == step for a, b in zip(order, order[1:])) for step in steps)


def _mixed(tiles: Sequence[int], step: int) -> bool:
    """One in each suit, each as far from the one before."""
    order = sorted(i % 9 for i in tiles)
    return len({i // 9 for i in tiles}) == 3 and order[1] - order[0] == order[2] - order[1] == step


def _of_chows(chows: Sequence[int], pair: int) -> Counter:
    """The best patterns of several sequences, each given by its lowest tile."""
    if len(chows) == 4:
        order, suits = sorted(chows), sorted(i // 9 for i in chows)
        ends = sorted(i % 9 for i in chows) == [0, 0, 6, 6] and pair < HONOR and pair % 9 == 4
        if len(set(chows)) == 1:
            return Counter({"quadruple-chow": 1})
        if ends and suits[0] == suits[3] == pair // 9:
            return Counter({"pure-terminal-chows": 1})
        if _shifted(order, (1, 2)):
            return Counter({"four-pure-shifted-chows": 1})
        if ends and len(set(chows)) == 4 and len(set(suits) | {pair // 9}) == 3:
            return Counter({"three-suited-terminal-chows": 1})
    ways = [Counter(_pairs(chows, list(range(len(chows)))))]
    for three in combinations(range(len(chows)), 3):
        tiles = [chows[i] for i in three]
        key = ("pure-triple-chow" if len(set(tiles)) == 1 else "pure-straight" if _shifted(tiles, (3,)) else "pure-shifted-chows" if _shifted(tiles, (1, 2))
               else "mixed-straight" if _mixed(tiles, 3) else "mixed-triple-chow" if _mixed(tiles, 0) else "mixed-shifted-chows" if _mixed(tiles, 1) else "")
        if key:
            ways.append(Counter({key: 1}) + _pairs(chows, [min(three) if i in three else i for i in range(len(chows))]))
    return max(ways, key=_worth)


def _pairs(chows: Sequence[int], joined: list[int]) -> Counter:
    """Patterns of two sequences. `joined`: which ones have been combined already. A sequence can only be added to others once."""
    found: Counter = Counter()
    for a, b in combinations(range(len(chows)), 2):
        low, high = sorted((chows[a], chows[b]))
        same, apart = low // 9 == high // 9, high % 9 - low % 9
        key = ("pure-double-chow" if low == high else "mixed-double-chow" if not same and not apart
               else "short-straight" if same and apart == 3 else "two-terminal-chows" if same and apart == 6 else "")
        if key and joined[a] != joined[b]:
            found[key] += 1
            joined = [joined[a] if n == joined[b] else n for n in joined]
    return found


def _of_pungs(pungs: Sequence[int]) -> Counter:
    """The best patterns of several triplets of suit tiles."""
    if len(pungs) == 4 and _shifted(pungs, (1,)):
        return Counter({"four-pure-shifted-pungs": 1})
    ways = []
    for three in [(), *combinations(range(len(pungs)), 3)]:
        tiles = [pungs[i] for i in three]
        key = "" if not three else "pure-shifted-pungs" if _shifted(tiles, (1,)) else "triple-pung" if _mixed(tiles, 0) else "mixed-shifted-pungs" if _mixed(tiles, 1) else ""
        if three and not key:
            continue
        found = Counter({key: 1} if key else {})
        for a, b in combinations(range(len(pungs)), 2):
            if pungs[a] % 9 == pungs[b] % 9 and not (a in three and b in three):
                found["double-pung"] += 1
        ways.append(found)
    return max(ways, key=_worth)


def _of_sets(sets: Sequence[Set], pair: int, wind: int, prevalent: int) -> Counter:
    """Patterns of the sets and the pair. After a Knitted Straight there's one set."""
    chows, pungs = [s.tile for s in sets if s.kind == "sequence"], [s.tile for s in sets if s.kind != "sequence"]
    found = _of_chows(chows, pair) + _of_pungs([i for i in pungs if i < HONOR])
    winds, dragons = [i for i in pungs if HONOR <= i < DRAGON], [i for i in pungs if i >= DRAGON]
    if len(winds) == 4:
        found["big-four-winds"] = 1
    elif len(winds) == 3:
        found["little-four-winds" if HONOR <= pair < DRAGON else "big-three-winds"] = 1
    if len(dragons) == 3:
        found["big-three-dragons"] = 1
    elif len(dragons) == 2:
        found["little-three-dragons" if pair >= DRAGON else "two-dragon-pungs"] = 1
    elif dragons:
        found["dragon-pung"] = 1
    found["prevalent-wind"], found["seat-wind"] = int(prevalent in winds), int(wind in winds)
    found["pung-of-terminals"] = sum(i in ENDS and i < HONOR for i in pungs) + (sum(i not in (wind, prevalent) for i in winds) if len(winds) < 3 else 0)

    hidden = sum(s.concealed for s in sets if s.kind != "sequence")
    closed, opened = sum(s.kind == "kong" and s.concealed for s in sets), sum(s.kind == "kong" and not s.concealed for s in sets)
    if closed + opened >= 3:
        found["four-kongs" if closed + opened == 4 else "three-kongs"] = 1
    elif closed + opened == 2:
        found["two-concealed-kongs" if closed == 2 else "two-mixed-kongs" if closed else "two-melded-kongs"] = 1
    elif closed + opened:
        found["concealed-kong" if closed else "melded-kong"] = 1
    if hidden >= 2:
        found[("two", "three", "four")[hidden - 2] + "-concealed-pungs"] = 1

    if len(pungs) == 4:
        found["all-pungs"] = 1
        if all(i < HONOR and i % 2 != i // 9 % 2 for i in [*pungs, pair]):                           # 2, 4, 6 and 8
            found["all-even-pungs"] = 1
    if not pungs and pair < HONOR:
        found["all-chows"] = 1
    if len(sets) == 4:
        if pair in ENDS and all(any(i in ENDS for i in s.tiles) for s in sets):
            found["outside-hand"] = 1
        if pair < HONOR and pair % 9 == 4 and all(any(i < HONOR and i % 9 == 4 for i in s.tiles) for s in sets):
            found["all-fives"] = 1
    return found


def _strip(found: Mapping[str, int]) -> Counter:
    """Without the patterns that others imply."""
    kept = Counter({key: n for key, n in found.items() if n})
    for key in list(kept):
        for other in IMPLIED[key]:
            if other in kept and key in found:
                del kept[other]
    return kept


def _worth(found: Mapping[str, int]) -> tuple:
    return sum(PATTERNS[key].points * n for key, n in found.items()), ",".join(sorted(key for key, n in found.items() if n))


def _arranged(counts: list[int], melds: Sequence[Set]) -> Iterator[tuple[int, list[Set], bool]]:
    """Every way to make sets and a pair: the pair, the sets that aren't melds, and whether the rest is a Knitted Straight."""
    for knitted in (None, *KNITTED):
        if knitted and (len(melds) > 1 or not all(counts[i] for i in knitted)):
            continue
        rest = [n - (knitted is not None and i in knitted) for i, n in enumerate(counts)]
        for pair in range(34):
            if rest[pair] >= 2:
                rest[pair] -= 2
                for sets in _sets(rest):
                    yield pair, sets, knitted is not None
                rest[pair] += 2


def _special(counts: Sequence[int]) -> Counter:
    """Hands without sets. Empty if it's none of them."""
    if all(counts[i] for i in ENDS):
        return Counter({"thirteen-orphans": 1})
    if all(n % 2 == 0 for n in counts):
        tiles = [i for i in range(34) if counts[i]]
        return Counter({"seven-shifted-pairs" if len(tiles) == 7 and tiles[-1] < HONOR and _shifted(tiles, (1,)) else "seven-pairs": 1})
    tiles = {i for i in range(34) if counts[i]}
    if len(tiles) == 14 and (found := next((k for k in KNITTED if k.issuperset(i for i in tiles if i < HONOR)), None)):
        honors = sum(i >= HONOR for i in tiles)
        return Counter({"greater-honors-and-knitted" if honors == 7 else "lesser-honors-and-knitted": 1}) + Counter({"knitted-straight": int(found <= tiles)})
    return Counter()


def _wins(counts: list[int], melds: Sequence[Set]) -> bool:
    return not melds and bool(_special(counts)) or next(_arranged(counts, melds), None) is not None


def _one_wait(rest: list[int], melds: Sequence[Set]) -> bool:
    """Whether only one tile could complete the hand."""
    waits = 0
    for i in range(34):
        if rest[i] < 4:
            rest[i] += 1
            waits += _wins(rest, melds)
            rest[i] -= 1
    return waits == 1


def patterns(tiles: Mapping, wind: int, prevalent: int, self_draw: bool, lucky: Iterable[str] = ()) -> dict[str, int]:
    """The patterns of a hand from `read`, arranged for the most points. The winds are from 0 for east.

    `lucky` are the patterns that tiles don't show, such as Last Tile Draw, with one "flower" for each.
    """
    hand, melds, win = [NUMBER[tile] for tile in tiles["hand"]], _melds(tiles["melds"]), NUMBER[tiles["win"]]
    counts = [hand.count(i) for i in range(34)]
    every = list(counts)
    for i in (i for m in melds for i in m.tiles):
        every[i] += 1
    luck, closed = Counter(lucky), all(m.concealed for m in melds)
    if "replacement-tile" in luck and not any(m.kind == "kong" for m in melds):
        raise ScoreError(tr("{name} needs a kong.", name=tr(PATTERNS["replacement-tile"].name)))
    for key in ("robbing-the-kong", "last-tile"):
        if key in luck:
            check_alone(tiles, PATTERNS[key].name, key != "last-tile")
    rest = [n - (i == win) for i, n in enumerate(counts)]
    single = _one_wait(rest, melds)
    general = _about_tiles(every, {m.tile for m in melds if m.kind == "kong"}) + Counter({key: n for key, n in luck.items() if key != "flower"})
    if closed:
        general["fully-concealed" if self_draw else "concealed-hand"] = 1
    general["self-drawn"] = int(self_draw)

    ways = []
    if not melds and (found := _special(counts)):
        ways.append(found)
    gates = not melds and win < HONOR and rest[win // 9 * 9:win // 9 * 9 + 9] == [3, 1, 1, 1, 1, 1, 1, 1, 3]
    for pair, sets, knitted in _arranged(counts, melds):
        # Which of them the winning tile completed: the pair, a set, or a knitted sequence.
        places = ([-1] if pair == win else []) + [n for n, s in enumerate(sets) if win in s.tiles and s not in sets[:n]]
        for place in places or [None]:
            made, wait = list(sets), ""
            if place == -1:
                wait = "single-wait"
            elif place is not None and sets[place].kind == "sequence":
                at = win - sets[place].tile
                wait = "closed-wait" if at == 1 else "edge-wait" if (at, sets[place].tile % 9) in ((2, 0), (0, 6)) else ""
            elif place is not None and not self_draw:
                made[place] = Set("triplet", win, False)             # somebody else's tile completed it
            found = _of_sets([*made, *melds], pair, HONOR + wind, HONOR + prevalent)
            if knitted:
                found["knitted-straight"] = 1
            if gates:
                found["nine-gates"] = 1
            if wait and single:
                found[wait] = 1
            if len(melds) == 4 and not self_draw and not any(m.concealed for m in melds):
                found["melded-hand"] = 1
            ways.append(found)
    if not ways:
        raise ScoreError(tr("These tiles aren't a winning hand."))
    best = max((_strip(general + found) for found in ways), key=_worth)
    if not best:
        best["chicken-hand"] = 1
    if luck["flower"]:
        best["flower"] = min(luck["flower"], PATTERNS["flower"].most)
    return {key: best[key] for key in PATTERNS if best[key]}
