"""Zung Jung patterns from the tiles themselves. static/tiles.js does the same on the phone, and tests compare them.

A tile is written as 1m to 9m (characters), 1p to 9p (dots), 1s to 9s (bamboo), or 1z to 7z: east, south, west, north,
white, green and red. Inside this file it's a number from 0 to 33, in that order.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

from ..errors import ScoreError
from ..lang import tr
from .zung_jung import LIMIT, PATTERNS

TILES = [f"{n}{suit}" for suit in "mps" for n in range(1, 10)] + [f"{n}z" for n in range(1, 8)]
NUMBER = {tile: i for i, tile in enumerate(TILES)}
KINDS = ("sequence", "triplet", "kong")
LUCKY = tuple(p.key for p in PATTERNS.values() if p.number.startswith("9."))
FLOWERS = [f"{n}{color}" for color in "rb" for n in range(1, 5)]      # red are the seasons, and black the plants
HONOR, DRAGON = 27, 31                                               # where they start
ENDS = [i for i in range(34) if i >= HONOR or i % 9 in (0, 8)]


@dataclass(frozen=True)
class Set:
    kind: str
    tile: int                                                        # a sequence's lowest
    concealed: bool = True

    @property
    def tiles(self) -> list[int]:
        return [self.tile, self.tile + 1, self.tile + 2] if self.kind == "sequence" else [self.tile] * (4 if self.kind == "kong" else 3)


def read(data: Mapping) -> dict:
    """Checks tiles that were sent, and returns them as they're kept: {"hand": [...], "melds": [...], "win": "5m"}.

    `hand` has the tiles that aren't in melds, with the winning tile. A concealed kong is a meld that isn't open.
    """
    hand, melds = read_hand(data)
    if data.get("win") not in hand:
        raise ScoreError(tr("That can't be done."))
    return {"hand": hand, "melds": melds, "win": data["win"]}


def read_hand(data: Mapping, jokers: int = 0) -> tuple[list[str], list[dict]]:
    """The hand and the melds, checked. `jokers`: how many tiles aren't in the hand because they are jokers."""
    wrong = ScoreError(tr("That can't be done."))
    hand, melds = (data.get("hand"), data.get("melds")) if isinstance(data, Mapping) else (None, None)
    if not isinstance(hand, list) or not isinstance(melds, list) or len(melds) > 4 or len(hand) > 14:
        raise wrong
    if not all(isinstance(tile, str) and tile in NUMBER for tile in hand):
        raise wrong
    kept = []
    for meld in melds:
        if not isinstance(meld, Mapping):
            raise wrong
        kind, tile, is_open = meld.get("kind"), meld.get("tile"), meld.get("open")
        if kind not in KINDS or not isinstance(tile, str) or tile not in NUMBER or type(is_open) is not bool or not (is_open or kind == "kong"):
            raise wrong
        if kind == "sequence" and (NUMBER[tile] >= HONOR or NUMBER[tile] % 9 > 6):
            raise wrong
        kept.append({"kind": kind, "tile": tile, "open": is_open})
    if len(hand) + jokers != 14 - 3 * len(kept):
        raise ScoreError(tr("A winning hand has 14 tiles, and one more for each kong."))
    every = Counter(NUMBER[tile] for tile in hand)
    for meld in _melds(kept):
        every.update(meld.tiles)
    if max(every.values()) > 4:
        raise ScoreError(tr("There are only four of each tile."))
    return sorted(hand, key=NUMBER.get), kept


def read_flowers(data: Mapping) -> list[str]:
    """A hand's flowers, checked. Only some rulesets have them."""
    flowers = data.get("flowers", [])
    if not isinstance(flowers, list) or not all(isinstance(f, str) and f in FLOWERS for f in flowers) or len(set(flowers)) != len(flowers):
        raise ScoreError(tr("That can't be done."))
    return sorted(flowers, key=FLOWERS.index)


def _melds(melds: Iterable[Mapping]) -> list[Set]:
    return [Set(m["kind"], NUMBER[m["tile"]], not m["open"]) for m in melds]


def _sets(counts: list[int]) -> Iterator[list[Set]]:
    """Every way to make sets of all the tiles."""
    first = next((i for i, n in enumerate(counts) if n), None)
    if first is None:
        yield []
        return
    ways = [Set("triplet", first)] if counts[first] >= 3 else []
    if first < HONOR and first % 9 <= 6 and counts[first + 1] and counts[first + 2]:
        ways.append(Set("sequence", first))
    for way in ways:
        for tile in way.tiles:
            counts[tile] -= 1
        for rest in _sets(counts):
            yield [way, *rest]
        for tile in way.tiles:
            counts[tile] += 1


def _about_tiles(tiles: set[int]) -> dict[str, int]:
    """Patterns that only depend on which tiles there are."""
    suits, honors = {tile // 9 for tile in tiles if tile < HONOR}, any(tile >= HONOR for tile in tiles)
    found = {}
    if not suits:
        found["all-honors"] = 1
    elif len(suits) == 1:
        found["mixed-one-suit" if honors else "pure-one-suit"] = 1
    if not any(tile in ENDS for tile in tiles):
        found["no-terminals"] = 1
    elif suits and all(tile in ENDS for tile in tiles):
        found["mixed-greater-terminals" if honors else "pure-greater-terminals"] = 1
    return found


def _regular(pair: int, sets: list[Set], wind: int) -> dict[str, int]:
    """Patterns of four sets and a pair. `concealed` already says whether a discard completed a triplet."""
    found = _about_tiles({tile for s in sets for tile in s.tiles} | {pair})
    runs = Counter(s.tile for s in sets if s.kind == "sequence")
    triplets = {s.tile for s in sets if s.kind != "sequence"}
    kongs, hidden = sum(s.kind == "kong" for s in sets), sum(s.concealed for s in sets if s.kind != "sequence")

    if not triplets:
        found["all-sequences"] = 1
    if not runs:
        found["all-triplets"] = 1
    if hidden >= 2:
        found[("two", "three", "four")[hidden - 2] + "-concealed-triplets"] = 1
    if kongs:
        found[("one", "two", "three", "four")[kongs - 1] + "-kong"] = 1

    values = sum(tile >= DRAGON or tile == wind for tile in triplets)
    if values:
        found["value-honor"] = values
    dragons, winds = sum(tile >= DRAGON for tile in triplets), sum(HONOR <= tile < DRAGON for tile in triplets)
    if dragons == 3:
        found["big-three-dragons"] = 1
    elif dragons == 2 and pair >= DRAGON:
        found["small-three-dragons"] = 1
    if winds == 4:
        found["big-four-winds"] = 1
    elif winds >= 2 and HONOR <= pair < DRAGON:
        found["small-four-winds" if winds == 3 else "small-three-winds"] = 1
    elif winds == 3:
        found["big-three-winds"] = 1

    most, twice = max(runs.values(), default=0), sum(n == 2 for n in runs.values())
    if most >= 2:
        found[{4: "four-identical-sequences", 3: "three-identical-sequences"}.get(
            most, "two-identical-sequences-twice" if twice == 2 else "two-identical-sequences")] = 1
    for n in range(9):
        if all(n + suit in runs for suit in (0, 9, 18)):
            found["three-similar-sequences"] = 1
        same = [n + suit in triplets for suit in (0, 9, 18)]
        if all(same):
            found["three-similar-triplets"] = 1
        elif sum(same) == 2 and pair == n + 9 * same.index(False):
            found["small-three-similar-triplets"] = 1
    if any(all(suit + n in runs for n in (0, 3, 6)) for suit in (0, 9, 18)):
        found["nine-tile-straight"] = 1
    longest = max((next(n for n in range(1, 5) if tile + n not in triplets or tile + n >= HONOR or (tile + n) % 9 == 0)
                   for tile in triplets if tile < HONOR), default=0)
    if longest >= 3:
        found["four-consecutive-triplets" if longest == 4 else "three-consecutive-triplets"] = 1

    if not any("greater" in key or key == "all-honors" for key in found) and pair in ENDS and all(any(tile in ENDS for tile in s.tiles) for s in sets):
        honors = pair >= HONOR or any(s.tile >= HONOR for s in sets)
        found["mixed-lesser-terminals" if honors else "pure-lesser-terminals"] = 1
    return found


def _worth(found: Mapping[str, int]) -> tuple:
    """To choose between ways to arrange the same tiles."""
    total, highest = sum(PATTERNS[key].points * n for key, n in found.items()), max((PATTERNS[key].points for key in found), default=0)
    return highest if highest >= LIMIT else min(total, LIMIT), total, ",".join(sorted(found))


def check_alone(tiles: Mapping, name: str, also_open: bool = True) -> None:
    """A robbed tile, or the last of its kind, is the only one that the winner has: the others are on the table."""
    win = NUMBER[tiles["win"]]
    if tiles["hand"].count(tiles["win"]) > 1 or also_open and any(win in m.tiles for m in _melds(tiles["melds"])):
        raise ScoreError(tr("{name}: the winner can't have a second tile like the winning one.", name=tr(name)))


def patterns(tiles: Mapping, wind: int, self_draw: bool, lucky: Iterable[str] = ()) -> dict[str, int]:
    """The patterns of a hand from `read`, arranged for the most points. `wind`: the winner's, from 0 for east.

    `lucky` are the patterns that tiles don't show, such as Final Draw.
    """
    hand, melds, win = sorted(NUMBER[tile] for tile in tiles["hand"]), _melds(tiles["melds"]), NUMBER[tiles["win"]]
    counts = [hand.count(i) for i in range(34)]
    ways = []
    if not melds:
        if all(counts[i] for i in ENDS):
            ways.append({"thirteen-terminals": 1})
        if all(n % 2 == 0 for n in counts):
            ways.append({"seven-pairs": 1} | _about_tiles(set(hand)))
    for pair in range(34):
        if counts[pair] < 2:
            continue
        counts[pair] -= 2
        for sets in _sets(counts):
            if not self_draw and win != pair and not any(s.kind == "sequence" and win in s.tiles for s in sets):
                sets = [Set(s.kind, s.tile, s.tile != win) for s in sets]             # somebody else's tile completed it
            found = _regular(pair, sets + melds, HONOR + wind)
            if all(m.concealed for m in melds):
                found["concealed-hand"] = 1
            rest = [n - (i == win) for i, n in enumerate(hand.count(i) for i in range(34))]
            if not melds and "pure-one-suit" in found and rest[win // 9 * 9:win // 9 * 9 + 9] == [3, 1, 1, 1, 1, 1, 1, 1, 3]:
                found["nine-gates"] = 1
            ways.append(found)
        counts[pair] += 2
    if not ways:
        raise ScoreError(tr("These tiles aren't a winning hand."))
    if "win-on-kong" in lucky and not any(m.kind == "kong" for m in melds):
        raise ScoreError(tr("{name} needs a kong.", name=tr(PATTERNS["win-on-kong"].name)))
    if "robbing-a-kong" in lucky:
        check_alone(tiles, PATTERNS["robbing-a-kong"].name)
    best = max(ways, key=_worth) | {key: 1 for key in lucky}
    return {key: best[key] for key in PATTERNS if key in best}
