"""ORAMA 108 patterns from the tiles themselves. static/orama_tiles.js does the same on the phone, and tests compare them.

Tiles are written as in tiles.py. Another tile is the joker in every hand. Jokers are only counted, and flowers are 1r to 4r for
the red ones and 1b to 4b for the black ones.

A joker that's used as the tile it is remains a joker, so the hand has one. A flower that's a joker isn't a flower of the hand: it can
still have no flowers, winds or dragons.

A joker beside real tiles stands for whichever is worth the most. A pair or set of nothing but jokers fits in with every
pattern, but isn't a pair or set of any tile in particular: three jokers are never also a triplet of dragons.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping

from ..errors import ScoreError
from ..lang import tr
from . import orama, tiles
from .tiles import DRAGON, ENDS, HONOR, NUMBER

FLOWERS = [f"{n}{color}" for color in "rb" for n in range(1, 5)]
RED_DRAGON = 33
GATES = [3, 1, 1, 1, 1, 1, 1, 1, 3]

Part = tuple[str, int | None]                                        # a set's kind and (lowest) tile. None: only jokers


def read(data: Mapping) -> dict:
    """Checks tiles that were sent, and returns them as they're kept: {"hand": [...], "melds": [...], "jokers": 1, "flowers": ["2r"]}.

    `joker` says which tile it was, or "r" or "b" if it was the red or black flowers. Hands from before that was asked don't have it."""
    wrong = ScoreError(tr("That can't be done."))
    if not isinstance(data, Mapping):
        raise wrong
    jokers, flowers = data.get("jokers", 0), data.get("flowers", [])
    if type(jokers) is not int or not 0 <= jokers <= 4 or not isinstance(flowers, list) or len(flowers) > 8:
        raise wrong
    if not all(isinstance(f, str) and f in FLOWERS for f in flowers) or len(set(flowers)) != len(flowers):
        raise wrong
    hand, melds = tiles.read_hand(data, jokers)
    kept = {"hand": hand, "melds": melds, "jokers": jokers, "flowers": sorted(flowers, key=FLOWERS.index)}
    joker = data.get("joker")
    if joker is None:
        return kept
    if not isinstance(joker, str) or joker not in NUMBER and joker not in ("r", "b"):
        raise wrong
    if joker in hand or any(f[1] == joker for f in flowers) or any(NUMBER.get(joker) in meld.tiles for meld in tiles._melds(melds)):
        raise ScoreError(tr("The joker is also in this hand as an ordinary tile."))
    return kept | {"joker": joker}


def kongs(given: Mapping) -> list[int]:
    """How many concealed and open ones the hand has."""
    return [sum(m["kind"] == "kong" and m["open"] == is_open for m in given["melds"]) for is_open in (False, True)]


def _ways(counts: list[int], jokers: int, sets: int, pair: bool) -> Iterator[tuple[list[Part], int | None]]:
    """Every way to make this many sets, and a pair if `pair`, of all the tiles and jokers.

    The lowest tile is used first. A joker never takes the place of a tile that's there: that would only swap the two.
    """
    first = next((i for i, n in enumerate(counts) if n), None)
    if first is None:                                                # what's left is only jokers
        if sets == 0:
            yield [], None
        else:                                                        # there are four at most, so it's one set
            yield [("triplet", None)], None
            yield [("sequence", None)], None
        return
    options: list[tuple[str, int]] = []
    if pair:
        options.append(("pair", first))
    if sets:
        options.append(("triplet", first))
        if first < HONOR:
            options += [("sequence", start) for start in range(first - 2, first + 1) if start >= 0 and start // 9 == first // 9 and start % 9 <= 6]
    for kind, tile in options:
        wanted = [tile, tile + 1, tile + 2] if kind == "sequence" else [tile] * (2 if kind == "pair" else 3)
        used = [t for t, n in Counter(wanted).items() for _ in range(min(n, counts[t]))]
        missing = len(wanted) - len(used)
        if missing > jokers:
            continue
        for t in used:
            counts[t] -= 1
        for more, its_pair in _ways(counts, jokers - missing, sets - (kind != "pair"), pair and kind != "pair"):
            yield (more, tile) if kind == "pair" else ([(kind, tile), *more], its_pair)
        for t in used:
            counts[t] += 1


def _about_tiles(found: dict[str, int], used: set[int], runs: bool) -> None:
    """Patterns that only depend on which tiles there are."""
    suits, honors = {t // 9 for t in used if t < HONOR}, any(t >= HONOR for t in used)
    if not suits:
        if not runs:
            found["all-honors"] = 1
        return
    if len(suits) == 1:
        found["mixed-flush" if honors else "all-flush"] = 1
    if not runs and all(t in ENDS for t in used):
        found["mixed-terminals" if honors else "all-terminals"] = 1


def _gates(sets: list[Part], pair: int | None) -> bool:
    """Whether they are 1112345678999 and another tile of one suit, whatever the sets of jokers stand for."""
    counts = [0] * 9
    open_ends = [[]]                                                 # what a pair or set of jokers may stand for
    for kind, tile in [*sets, ("pair", pair)]:
        def its(n: int, kind: str = kind) -> list[int]:
            return [n, n + 1, n + 2] if kind == "sequence" else [n] * (2 if kind == "pair" else 3)
        if tile is None:
            open_ends = [[*known, *its(n)] for known in open_ends for n in range(7 if kind == "sequence" else 9)]
        else:
            for t in its(tile % 9):
                counts[t] += 1
    return any(sum(max(0, n + more.count(i) - GATES[i]) for i, n in enumerate(counts)) == 1 for more in open_ends)


def _regular(sets: list[Part], pair: int | None, jokers: int, seat: int, table: int, melds: bool) -> dict[str, int]:
    """Patterns of four sets and a pair."""
    found: dict[str, int] = {}
    runs = [tile for kind, tile in sets if kind == "sequence"]
    solid = {tile for kind, tile in sets if kind != "sequence" and tile is not None}
    used = solid | {t + n for t in runs if t is not None for n in range(3)} | ({pair} if pair is not None else set())
    _about_tiles(found, used, bool(runs))
    if len(runs) == 4 and (pair is None or pair < DRAGON and pair not in (HONOR + seat, HONOR + table)):
        found["all-sequences"] = 1
    if any(all(suit + n in runs for n in (0, 3, 6)) for suit in (0, 9, 18)):
        found["pure-sequence"] = 1
    if "all-flush" in found and not melds and _gates(sets, pair):
        del found["all-flush"]
        found["nine-gates"] = 1

    dragons, winds = sum(t >= DRAGON for t in solid), sum(HONOR <= t < DRAGON for t in solid)
    if dragons == 3:
        found["big-three-dragons"] = 1
    elif dragons == 2 and pair is not None and pair >= DRAGON and pair not in solid:
        found["small-three-dragons"] = 1
    if winds == 4:
        found["big-four-winds"] = 1
    elif winds == 3 and pair is not None and HONOR <= pair < DRAGON and pair not in solid:
        found["small-four-winds"] = 1
    honors = "all-honors" in found
    if all(kind == "kong" for kind, _ in sets):
        found["all-kongs"] = 1
    elif not runs and not honors and winds < 4:
        found["all-triplets"] = 1
    if not honors and dragons < 3:
        if RED_DRAGON in solid:
            found["red-dragon"] = 1
        if others := dragons - (RED_DRAGON in solid):
            found["other-dragon"] = others
    if not honors and winds < 4 and "small-four-winds" not in found:
        if HONOR + table in solid:
            found["table-wind"] = 1
        if HONOR + seat in solid:
            found["seat-wind"] = 1
    if pair is not None and pair < HONOR and pair % 9 in (1, 7):
        found["pair-of-2-or-8"] = 1
    _count_jokers(found, jokers, pair is None, ("triplet", None) in sets)
    if any(t >= HONOR for t in used):
        found["honors"] = 1
    return found


def _count_jokers(found: dict[str, int], jokers: int, pair: bool = False, triplet: bool = False) -> None:
    if jokers == 4:
        found["four-jokers"] = 1                                     # and nothing else for jokers
        return
    if pair:
        found["joker-pair"] = 1
    if triplet:
        found["joker-triplet"] = 1
    if rest := jokers - 2 * pair - 3 * triplet:
        found["joker"] = rest


def _count_flowers(found: dict[str, int], flowers: list[str], seat: int) -> None:
    if len(flowers) == 8:
        found["eight-flowers"] = 1
        return
    of_seat = 0
    for color, all_four in (("r", "four-red-flowers"), ("b", "four-black-flowers")):
        those = [f for f in flowers if f[1] == color]
        if len(those) == 4:
            found[all_four] = 1
            continue
        if color == "r" and those:
            found["red-flower"] = len(those)
        of_seat += f"{seat + 1}{color}" in those
    if of_seat:
        found["seat-flower"] = of_seat


def patterns(given: Mapping, seat: int, table: int, self_draw: bool) -> dict[str, int]:
    """The patterns of a hand from `read`, arranged for the most points. `seat` and `table`: the winds, from 0 for east."""
    hand, jokers, flowers = [NUMBER[tile] for tile in given["hand"]], given["jokers"], given["flowers"]
    melds: list[Part] = [(m["kind"], NUMBER[m["tile"]]) for m in given["melds"]]
    counts = [hand.count(i) for i in range(34)]
    ways = {(tuple(sorted(sets, key=str)), pair) for sets, pair in _ways(list(counts), jokers, 4 - len(melds), True)}
    found = [_regular([*sets, *melds], pair, jokers, seat, table, bool(melds)) for sets, pair in ways]
    honors = {"honors": 1} if any(i >= HONOR for i in hand) or any(tile >= HONOR for _, tile in melds) else {}
    if not melds:
        spare = jokers - sum(n % 2 for n in counts)
        if spare >= 0:                                               # the rest of them are pairs of their own
            pairs = {"seven-pairs": 1} | honors
            _about_tiles(pairs, set(hand), False)
            _count_jokers(pairs, jokers, spare == 2)
            found.append(pairs)
        if all(i in ENDS for i in hand) and sum(max(0, n - 1) for n in counts) <= 1:
            orphans = {"thirteen-orphans": 1, "mixed-terminals": 1, "honors": 1}
            _count_jokers(orphans, jokers)
            found.append(orphans)
    if jokers == 4 or len(flowers) == 8:                             # they win as they are
        found.append({"four-jokers": 1} | honors if jokers == 4 else dict(honors))
        if jokers < 4:
            _count_jokers(found[-1], jokers)
    if not found:
        raise ScoreError(tr("These tiles aren't a winning hand."))

    always: dict[str, int] = {}
    _count_flowers(always, flowers, seat)
    if not any(m["open"] for m in given["melds"]):
        always["all-from-wall" if self_draw else "closed-hand"] = 1
    complete = []
    for way in found:
        plain = {} if way.pop("honors", 0) or flowers else {"no-flowers-or-honors": 1}
        complete.append(orama.complete(way | always | plain, self_draw))
    return max(complete, key=lambda way: (sum(orama.points_of(way).values()), ",".join(sorted(way))))
