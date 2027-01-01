"""The rulesets that only casual games have: Hong Kong, Sichuan, Taiwan, Filipino and American mahjong, as on mahyong.club.

They are alike enough to share this file. Each is a `Game`, which play.py uses like a module such as mcr.py. A hand is entered with its
patterns, or with what the players counted themselves: fan, tai or points. There are no tiles. static/variants.js does the same on the
phone, and tests/test_variants.py checks that both agree.

Seats are numbers from 0 to 3, as in zung_jung.py.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ..errors import ScoreError
from ..lang import later, tr
from .riichi import OrderError

SEATS = range(4)
HK_VALUES = (1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128)                # by fan
TAIWAN_BASE = 3
SICHUAN_MOST = 4                                                     # fan that count
PIG = 16                                                             # to each of the others, for keeping the suit that had to be thrown
READY = (0, 1, 2, 4, 8, 16)                                          # what a hand in Sichuan can be worth, and 0
KONGS = {"concealed": 2, "discard": 2, "added": 1}                   # what each pays for one in Sichuan
MOST_AT_ONCE = 30


@dataclass(frozen=True)
class Options:
    """There's nothing to choose."""


@dataclass(frozen=True)
class Flowers:
    flowers: Literal["no", "yes"] = "no"


@dataclass(frozen=True)
class Pattern:
    key: str
    points: int                                                      # or fan, or tai
    name: str
    note: str
    without: str = ""                                                # what it can't be together with, or "*" if it counts alone
    adds: str = ""                                                   # what's always there with it, and counts as well
    win: Literal["", "self-draw", "discard"] = ""
    most: int = 1
    east: Literal["", "winner", "discarder", "other"] = ""           # who has to be East. "other": not the winner
    auto: bool = False                                               # it follows from how the hand was won
    flower: bool = False                                             # only if the game has flowers
    example: str = ""                                                # as in examples.py


@dataclass(frozen=True)
class Game:
    key: str
    unit: Literal["fan", "tai", "points"]                            # what its patterns are counted in
    groups: Mapping[str, Sequence[Pattern]]
    least: int                                                       # of these units
    most: int
    intro: Sequence[tuple[str, dict]]
    stays: Literal["", "win", "draw", "first"] = ""                  # when East deals again: after winning, also if nobody won, or whoever won first deals
    sums: Sequence[tuple[Sequence[str], int]] = ()                   # patterns that can't count more often than that together
    Options: type = Options
    PATTERNS: dict[str, Pattern] = field(init=False)
    CLASHES: dict[str, frozenset[str]] = field(init=False)

    def __post_init__(self):
        every = {p.key: p for patterns in self.groups.values() for p in patterns}
        said = {p.key: set(every) - {p.key} if p.without == "*" else set(p.without.split()) for p in every.values()}
        object.__setattr__(self, "PATTERNS", every)
        object.__setattr__(self, "CLASHES", {key: frozenset(said[key] | {other for other in every if key in said[other]}) for key in every})

    def complete(self, patterns: Mapping[str, int], self_draw: bool) -> dict[str, int]:
        """Also with what follows from the others, and from how the hand was won."""
        every, found = self.PATTERNS, {key: n for key, n in patterns.items() if key != "zimo"}

        def add(key: str) -> None:
            if key in every and key not in found and not any(other in self.CLASHES[key] for other in found):
                found[key] = 1
        for key in list(found):
            for other in every[key].adds.split() if key in every else ():
                add(other)
        if self_draw and "closed" in found and "closed-zimo" in every:
            del found["closed"]
            found["closed-zimo"] = 1
        if self_draw:
            add("zimo")
        add("win")
        return {key: found[key] for key in [*(k for k in every if k in found), *(k for k in found if k not in every)]}

    def points_of(self, patterns: Mapping[str, int]) -> dict[str, int]:
        found = {key: self.PATTERNS[key].points * n for key, n in patterns.items()}
        if "no-joker" in found:                                      # it doubles the others
            found["no-joker"] = sum(n for key, n in found.items() if key != "no-joker")
        return found

    def count_of(self, result: Mapping) -> int:
        """What a hand was worth in the units of its game."""
        n = sum(self.points_of(result["patterns"]).values()) if "patterns" in result else result[self.unit]
        return min(n, self.most) if self.key in ("hong-kong", "sichuan") else n

    def worth(self, count: int) -> int:
        """In points."""
        return {"hong-kong": lambda: HK_VALUES[min(count, self.most)], "sichuan": lambda: 2 ** min(count, self.most), "taiwan": lambda: TAIWAN_BASE + count}.get(self.key, lambda: count)()

    def check(self, patterns: Mapping[str, int], self_draw: bool, options, winner: int, discarder: int | None, east: int) -> dict[str, int]:
        """The hand's patterns, completed. Combinations that break the rules are refused."""
        chosen = self.complete(patterns, self_draw)
        for key, times in chosen.items():
            p = self.PATTERNS.get(key)
            if p is None or p.flower and options.flowers != "yes":
                raise ScoreError(tr("There's no pattern called “{name}”.", name=tr(p.name) if p else key))
            if not 1 <= times <= p.most:
                raise ScoreError(tr("{name} can't be counted {n} times.", name=tr(p.name), n=times))
            if p.win == "self-draw" and not self_draw:
                raise ScoreError(tr("{name} needs a self-drawn win.", name=tr(p.name)))
            if p.win == "discard" and self_draw:
                raise ScoreError(tr("{name} needs a win on another player's tile.", name=tr(p.name)))
            if p.east == "winner" and winner != east or p.east == "other" and winner == east or p.east == "discarder" and discarder != east:
                raise ScoreError(tr("{name} doesn't fit to who was East.", name=tr(p.name)))
        keys = list(chosen)
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if b in self.CLASHES[a]:
                    raise ScoreError(tr("{a} and {b} can't be counted together.", a=tr(self.PATTERNS[a].name), b=tr(self.PATTERNS[b].name)))
        for some, most in self.sums:
            if sum(chosen.get(key, 0) for key in some) > most:
                raise ScoreError(tr("No hand can have all of these: {names}.", names=", ".join(tr(self.PATTERNS[key].name) for key in some)))
        if self.key == "american" and not set(chosen) - {"no-joker"}:
            raise ScoreError(tr("Choose which hand of the card it was."))
        return chosen

    def read(self, data: Mapping) -> dict:
        """A result as it's kept: {"winner": None} if nobody won. Otherwise with the discarder (None: the winner drew the tile), and
        either the patterns or what they add up to, as `fan`, `tai` or `points`. What else there is depends on the game:
        `liable` in Hong Kong: the seat that pays a self-drawn win for all three.
        `at_once` in the Filipino game: for each seat, what each of the others paid it at once.
        In Sichuan `paid_kongs`: [{"seat": 0, "kind": "concealed"}, {"seat": 1, "kind": "discard", "from": 2}, …], those since the win before;
        `same_tile`, if it was won on the tile of the win before; and if nobody won, `ready`: what each seat's hand could have been worth, 0 if it wasn't ready,
        and `pigs`: the seats that still had the suit they had to throw."""
        wrong = ScoreError(tr("That can't be done."))

        def seat(value, may_be_none: bool = True) -> int | None:
            if value is None and may_be_none or type(value) is int and value in SEATS:
                return value
            raise wrong

        def numbers(name: str, allowed: Sequence[int]) -> dict:
            value = data.get(name)
            if value is None:
                return {}
            if not isinstance(value, list) or len(value) != 4 or not all(type(n) is int and n in allowed for n in value):
                raise wrong
            return {name: list(value)} if any(value) else {}
        winner, extras = seat(data.get("winner")), {}
        if self.key == "filipino":
            extras |= numbers("at_once", range(MOST_AT_ONCE + 1))
        if self.key == "sichuan":
            extras |= _read_kongs(data.get("paid_kongs"), seat, wrong)
            if winner is None:
                extras |= numbers("ready", READY)
                pigs = data.get("pigs") or []
                if not isinstance(pigs, list) or len(pigs) > 4 or any("ready" in extras and extras["ready"][seat(n, False)] for n in pigs):
                    raise wrong
                if pigs:
                    extras["pigs"] = sorted({seat(n, False) for n in pigs})
        if winner is None:
            return {"winner": None} | extras
        discarder = seat(data.get("discarder"))
        if discarder == winner:
            raise ScoreError(tr("The winner can't be the one who discarded the tile."))
        if self.key == "sichuan" and data.get("same_tile"):
            if discarder is None:
                raise wrong
            extras["same_tile"] = True
        if self.key == "hong-kong" and data.get("liable") is not None:
            extras["liable"] = seat(data["liable"])
            if discarder is not None or extras["liable"] == winner:
                raise wrong
        result = {"winner": winner, "discarder": discarder} | extras
        patterns, counted = data.get("patterns"), data.get(self.unit)
        if isinstance(patterns, dict) and counted is None:
            if len(patterns) > len(self.PATTERNS) or not all(isinstance(k, str) and type(n) is int for k, n in patterns.items()):
                raise wrong
            return result | {"patterns": dict(patterns)}
        if type(counted) is int and patterns is None:
            return result | {self.unit: counted}
        raise wrong

    def score(self, result: dict, options, state: Mapping) -> tuple[int, list[int]]:
        """What a hand from `read` is worth, and what each seat gains or loses. Its patterns are completed. `state`: see `after`."""
        winner, east, value = result["winner"], state["deals"] % 4, 0
        if gone := set(state.get("out", ())):
            if {winner, result.get("discarder")} & gone or any({kong["seat"], kong.get("from")} & gone for kong in result.get("paid_kongs", ())):
                raise OrderError(tr("Somebody who has won already doesn't play on in this hand."))
        if result.get("same_tile") and (not gone or state.get("discarder") != result["discarder"]):
            raise OrderError(tr("Nobody has won on this tile before."))
        changes = self._paid_at_once(result, state)
        if winner is not None:
            discarder = result["discarder"]
            if "patterns" in result:
                result["patterns"] = self.check(result["patterns"], discarder is None, options, winner, discarder, east)
            count = self.count_of(result)
            if count < self.least:
                raise ScoreError(tr("A hand needs at least {n} fan to win.", n=self.least) if self.unit == "fan" else tr("A hand can't be worth {n} points.", n=count))
            if "patterns" not in result and count > self.most and self.unit != "fan":
                raise ScoreError(tr("A hand can't be worth {n} points.", n=count))
            value = self.worth(count)
            for seat, n in enumerate(self._payments(result, value, state)):
                changes[seat] += n
        elif self.key == "sichuan":
            self._settle_up(result, state, changes)
        return value, changes

    def _payments(self, result: Mapping, value: int, state: Mapping) -> list[int]:
        """What the win itself changes."""
        changes, winner, discarder, east = [0] * 4, result["winner"], result["discarder"], state["deals"] % 4
        self_draw = discarder is None
        for seat in SEATS:
            if seat == winner or seat in state.get("out", ()):
                continue
            payer, n = seat, 0
            if self.key == "hong-kong":
                n = value // 2 if self_draw else value if seat == discarder else 0
                payer = result.get("liable", seat)
            elif self.key == "taiwan" and (self_draw or seat == discarder):
                n = value + (1 + 2 * state["repeats"] if east in (seat, winner) else 0)
            elif self.key == "sichuan" and (self_draw or seat == discarder):
                n = value + self_draw
            elif self.key in ("filipino", "american"):
                n = value * (2 if self_draw or seat == discarder else 1)
            changes[payer] -= n
            changes[winner] += n
        return changes

    def _paid_at_once(self, result: Mapping, state: Mapping) -> list[int]:
        changes = [0] * 4
        for seat, each in enumerate(result.get("at_once", ())):
            for other in SEATS:
                changes[other] += 3 * each if other == seat else -each
        for _, kong in _kongs(result, state):
            for seat in SEATS:
                changes[seat] += kong[seat]
        return changes

    def _settle_up(self, result: Mapping, state: Mapping, changes: list[int]) -> None:
        """Sichuan, with the wall used up: what those who still play owe to each other."""
        ready, pigs, out = result.get("ready", [0] * 4), result.get("pigs", ()), state.get("out", ())
        if any(ready[seat] or seat in pigs for seat in out):
            raise OrderError(tr("Somebody who has won already doesn't play on in this hand."))
        kongs = [*state.get("kongs", ()), *_kongs(result, state)]
        for seat in SEATS:
            if seat in pigs:
                for other in SEATS:
                    changes[other] += -3 * PIG if other == seat else PIG
            elif seat not in out and not ready[seat]:
                for other in SEATS:
                    changes[other] += ready[other]
                    changes[seat] -= ready[other]
            if seat not in out and not ready[seat]:
                for whose, paid in kongs:
                    if whose == seat:
                        for other in SEATS:
                            changes[other] -= paid[other]

    @property
    def start(self) -> dict:
        """The state before the first hand."""
        if self.stays == "first":
            return {"deals": 0, "out": [], "kongs": [], "heir": None, "discarder": None}
        return {"deals": 0} | ({"repeats": 0} if self.stays else {})

    def after(self, state: Mapping, result: Mapping) -> dict:
        """The state for the next hand: see deals.py. `repeats`: how often East has stayed. In Sichuan the others play on after somebody has won.
        `out` are those who have, `kongs` what was paid for them, `heir` is who deals next, and `deals` only says who is East."""
        winner, east = result["winner"], state["deals"] % 4
        if self.stays == "first":
            out, kongs = [*state["out"], *([] if winner is None else [winner])], [*state["kongs"], *_kongs(result, state)]
            heir = result["discarder"] if result.get("same_tile") and len(out) == 2 else winner if state["heir"] is None else state["heir"]
            if winner is None or len(out) > 2:
                return self.start | {"deals": east if heir is None else heir}
            return {"deals": state["deals"], "out": out, "kongs": kongs, "heir": heir, "discarder": result["discarder"]}
        if self.stays and (winner == east or winner is None and self.stays == "draw"):
            return {"deals": state["deals"], "repeats": state["repeats"] + 1}
        return self.start | {"deals": state["deals"] + 1}

    def for_page(self, options) -> dict:
        """What a phone needs to work out a hand by itself: see static/variants.js."""
        return {
            "key": self.key, "unit": self.unit, "least": self.least, "most": self.most, "stays": self.stays, "sums": self.sums, "start": self.start,
            "values": HK_VALUES, "base": TAIWAN_BASE, "pig": PIG, "kongs": KONGS,
            "patterns": {p.key: {"points": p.points, "win": p.win, "most": p.most, "east": p.east, "auto": p.auto, "adds": p.adds.split(), "clashes": sorted(self.CLASHES[p.key])}
                         for p in self.PATTERNS.values() if not p.flower or getattr(options, "flowers", "") == "yes"},
        }


def _read_kongs(kongs, seat, wrong: ScoreError) -> dict:
    if not kongs:
        return {}
    if not isinstance(kongs, list) or len(kongs) > 12 or not all(isinstance(kong, dict) and kong.get("kind") in KONGS for kong in kongs):
        raise wrong
    found = [{"seat": seat(kong.get("seat"), False), "kind": kong["kind"]} | ({"from": seat(kong.get("from"), False)} if kong["kind"] == "discard" else {}) for kong in kongs]
    if any(kong["seat"] == kong.get("from") or sum(other["seat"] == kong["seat"] for other in found) > 4 for kong in found):
        raise wrong
    return {"paid_kongs": found}


def _kongs(result: Mapping, state: Mapping) -> list[list]:
    """What was paid for the kongs of a result, as [seat, changes]. Only those who still play pay."""
    found = []
    for kong in result.get("paid_kongs", ()):
        seat, n, changes = kong["seat"], KONGS[kong["kind"]], [0] * 4
        for other in SEATS:
            if other != seat and other not in state.get("out", ()) and kong.get("from", other) == other:
                changes[other] -= n
                changes[seat] += n
        found.append([seat, changes])
    return found


# ---- the patterns ---------------------------------------------------------------------------------

_WON = later("How it was won")
_LIMIT = later("Hands that count alone")
_FLOWERS = later("Flowers")
_TRIPLETS = "all-pung mixed-terminals seat-wind round-wind dragon small-dragons big-dragons little-winds"

HONG_KONG = Game("hong-kong", "fan", {
    later("The hand"): [
        Pattern("all-chow", 1, later("All Chow"), later("Four sequences and a pair."), _TRIPLETS, example="123m 456p 789s 234s | 55p"),
        Pattern("all-pung", 3, later("All Pung"), later("Four triplets or kongs and a pair."), example="222m 666p 888s 111z | 44p"),
        Pattern("mixed-terminals", 1, later("Mixed Terminals"), later("Only 1s, 9s, winds and dragons. All Pung counts as well."), "pure-flush", "all-pung", example="111m 999p 111s 333z 99m"),
        Pattern("half-flush", 3, later("Half Flush"), later("One suit, with winds or dragons."), "pure-flush", example="123s 567s 888s 111z 77z"),
        Pattern("pure-flush", 7, later("Pure Flush"), later("One suit, without winds and dragons."), "seat-wind round-wind dragon small-dragons big-dragons little-winds", example="123m 345m 678m 999m 22m"),
    ],
    later("Winds and dragons"): [
        Pattern("seat-wind", 1, later("Seat Wind"), later("A triplet of the winner's own wind. If it's the round's wind too, both count.")),
        Pattern("round-wind", 1, later("Round Wind"), later("A triplet of the round's wind.")),
        Pattern("dragon", 1, later("Dragon Pung"), later("A triplet of dragons. Each counts."), "small-dragons big-dragons little-winds", most=2, example="777z"),
        Pattern("small-dragons", 5, later("Small Three Dragons"), later("Two triplets of dragons, and a pair of the third."), "big-dragons little-winds", example="555z 666z 77z"),
        Pattern("big-dragons", 8, later("Big Three Dragons"), later("Triplets of all three dragons."), "little-winds", example="555z 666z 777z"),
        Pattern("little-winds", 6, later("Little Four Winds"), later("Three triplets of winds, and a pair of the fourth. Half Flush counts as well, but the seat and the round wind don't."), "seat-wind round-wind", "half-flush", example="111z 222z 333z 44z"),
    ],
    _WON: [
        Pattern("zimo", 1, later("Self-Drawn"), later("The winner drew the winning tile."), win="self-draw", auto=True),
        Pattern("concealed", 1, later("Concealed Hand"), later("No set was made with somebody's discard, apart from the winning tile.")),
        Pattern("win-on-kong", 1, later("Win on Kong"), later("The winning tile was the one drawn after a kong."), "last-tile", win="self-draw"),
        Pattern("robbing-a-kong", 1, later("Robbing a Kong"), later("Somebody was adding the winning tile to an open triplet."), "last-discard", win="discard"),
        Pattern("last-tile", 1, later("Last Tile of the Wall"), later("The last tile of the wall."), win="self-draw"),
        Pattern("last-discard", 1, later("Last Discard"), later("The discard after the last tile of the wall."), win="discard"),
    ],
    _FLOWERS: [
        Pattern("no-flowers", 1, later("No Flowers"), later("The winner had no flowers at all."), "own-flower flower-set", flower=True),
        Pattern("own-flower", 1, later("Own Flower"), later("The flower with the number of the winner's seat: 1 for East, 2 for South. There's a red one and a black one."), most=2, flower=True),
        Pattern("flower-set", 2, later("Set of Flowers"), later("All four red or all four black ones. Own Flower doesn't count beside it in the same color."), flower=True),
        Pattern("seven-flowers", 3, later("Seven Flowers"), later("Seven flowers win at once, whatever the other tiles are."), "*", win="self-draw", flower=True),
        Pattern("eight-flowers", 10, later("Eight Flowers"), later("All eight flowers win at once, whatever the other tiles are."), "*", win="self-draw", flower=True),
    ],
    _LIMIT: [
        Pattern("orphans", 10, later("Thirteen Orphans"), later("One of each 1, 9, wind and dragon, and one of them twice."), "*", example="119m 19p 19s 1234567z"),
        Pattern("nine-gates", 10, later("Nine Gates"), later("1112345678999 in one suit and one more tile of it, concealed."), "*", example="11123455678999s"),
        Pattern("big-winds", 10, later("Big Four Winds"), later("Triplets of all four winds."), "*", example="111z 222z 333z 444z | 88p"),
        Pattern("all-honors", 10, later("All Honors"), later("Only winds and dragons."), "*", example="111z 222z 555z 666z 77z"),
        Pattern("all-terminals", 10, later("All Terminals"), later("Only 1s and 9s."), "*", example="111m 999p 111s 999m 11p"),
        Pattern("four-concealed", 10, later("Four Concealed Pungs"), later("Four triplets that the winner drew."), "*", example="222m 666p 888s 333m 55m"),
        Pattern("four-kongs", 10, later("Eighteen Arhats"), later("Four kongs and a pair."), "*", example="2222m 8888s 5555p 1111z | 44m"),
        Pattern("heaven", 10, later("Blessing of Heaven"), later("East wins with the tiles that were dealt."), "*", win="self-draw", east="winner"),
        Pattern("earth", 10, later("Blessing of Earth"), later("Somebody wins on East's first discard."), "*", win="discard", east="discarder"),
    ],
}, least=3, most=10, stays="win", sums=((("own-flower", "flower-set"), 2),), Options=Flowers, intro=(
    (later("The numbers are fan. They're added up, but never to more than {n}, and a hand needs at least {least} to win."), {"n": 10, "least": 3}),
    (later("3 fan are 8 points, 4 are 16, 5 are 24, 6 are 32, 7 are 48, 8 are 64, 9 are 96, and 10 are 128."), {}),
    (later("Whoever discarded the winning tile pays all the points. If the winner drew it, each of the others pays half of them."), {}),
    (later("East deals again after winning."), {}),
))

_STARTS = "closed closed-zimo zimo single-wait all-from-others win-on-kong last-tile"
TAIWAN = Game("taiwan", "tai", {
    _WON: [
        Pattern("zimo", 1, later("Self-Drawn"), later("The winner drew the winning tile."), "closed closed-zimo", win="self-draw", auto=True),
        Pattern("closed", 1, later("Concealed Hand"), later("No set was made with somebody's discard, apart from the winning tile. If the winner drew that too, it's 3 for both."), "closed-zimo"),
        Pattern("closed-zimo", 3, later("Concealed and Self-Drawn"), later("A concealed hand, and the winner drew the winning tile."), win="self-draw", auto=True),
        Pattern("single-wait", 1, later("Single Wait"), later("Only one kind of tile could complete the hand.")),
        Pattern("all-from-others", 2, later("All from Others"), later("All five sets were open, and the winning tile was a discard, too."), "single-wait closed three-concealed four-concealed five-concealed", win="discard"),
        Pattern("win-on-kong", 1, later("Win on Kong"), later("The winning tile was the one drawn after a kong."), "last-tile", win="self-draw"),
        Pattern("robbing-a-kong", 1, later("Robbing a Kong"), later("Somebody was adding the winning tile to an open triplet."), "last-discard", win="discard"),
        Pattern("last-tile", 1, later("Last Tile of the Wall"), later("The last tile of the wall."), win="self-draw"),
        Pattern("last-discard", 1, later("Last Discard"), later("The discard after the last tile of the wall."), win="discard"),
        Pattern("heaven", 24, later("Blessing of Heaven"), later("East wins with the tiles that were dealt."), _STARTS, win="self-draw", east="winner"),
        Pattern("earth", 16, later("Blessing of Earth"), later("Another player wins with the first tile they draw."), _STARTS + " heaven", win="self-draw", east="other"),
    ],
    later("The hand"): [
        Pattern("all-sequences", 2, later("All Sequences"), later("Five sequences and a pair, without winds, dragons and flowers. It was won on a discard that could finish a sequence at either end."),
                "single-wait all-triplets three-concealed four-concealed five-concealed half-flush all-honors seat-wind round-wind dragon small-dragons big-dragons small-winds big-winds own-flower flower-set", win="discard"),
        Pattern("all-triplets", 4, later("All Triplets"), later("Five triplets or kongs and a pair.")),
        Pattern("three-concealed", 2, later("Three Concealed Triplets"), later("Three triplets that the winner drew."), "four-concealed five-concealed"),
        Pattern("four-concealed", 5, later("Four Concealed Triplets"), later("Four triplets that the winner drew."), "five-concealed"),
        Pattern("five-concealed", 8, later("Five Concealed Triplets"), later("Five triplets that the winner drew. All Triplets counts as well."), adds="all-triplets"),
        Pattern("half-flush", 4, later("Half Flush"), later("One suit, with winds or dragons."), "full-flush all-honors"),
        Pattern("full-flush", 8, later("Full Flush"), later("One suit, without winds and dragons."), "all-honors seat-wind round-wind dragon small-dragons big-dragons small-winds big-winds"),
        Pattern("all-honors", 16, later("All Honors"), later("Only winds and dragons. All Triplets doesn't count beside it."), "all-triplets"),
    ],
    later("Winds and dragons"): [
        Pattern("round-wind", 1, later("Round Wind"), later("A triplet of the round's wind.")),
        Pattern("seat-wind", 1, later("Seat Wind"), later("A triplet of the winner's own wind. If it's the round's wind too, both count.")),
        Pattern("dragon", 1, later("Dragon Pung"), later("A triplet of dragons. Each counts."), "small-dragons big-dragons", most=2),
        Pattern("small-dragons", 4, later("Small Three Dragons"), later("Two triplets of dragons, and a pair of the third."), "big-dragons small-winds big-winds"),
        Pattern("big-dragons", 8, later("Big Three Dragons"), later("Triplets of all three dragons."), "small-winds big-winds"),
        Pattern("small-winds", 8, later("Little Four Winds"), later("Three triplets of winds, and a pair of the fourth."), "big-winds"),
        Pattern("big-winds", 16, later("Big Four Winds"), later("Triplets of all four winds. The seat and the round wind don't count beside it."), "seat-wind round-wind"),
    ],
    _FLOWERS: [
        Pattern("own-flower", 1, later("Own Flower"), later("The flower with the number of the winner's seat: 1 for East, 2 for South. There's a red one and a black one."), most=2),
        Pattern("flower-set", 2, later("Set of Flowers"), later("All four red or all four black ones.")),
        Pattern("eight-flowers", 8, later("Eight Flowers"), later("All eight flowers win at once, whatever the other tiles are."), "*", win="self-draw"),
        Pattern("seven-rob-one", 8, later("Seven Rob One"), later("Somebody with seven flowers wins when another player gets the last one. That player pays."), "*", win="discard"),
    ],
}, least=0, most=150, stays="draw", sums=((("dragon", "big-winds"), 2),), intro=(
    (later("Everyone holds 16 tiles, so a hand that wins has five sets and a pair."), {}),
    (later("The numbers are tai. A hand is worth {n} points, and one more for each tai."), {"n": TAIWAN_BASE}),
    (later("Whoever discarded the winning tile pays. If the winner drew it, all three do. Between East and the winner it's 1 more, and 2 more for each time that East has dealt again."), {}),
    (later("East deals again after winning, or if nobody won."), {}),
))

_WAITS = "single back-to-back paningit"
FILIPINO = Game("filipino", "points", {
    later("The hand"): [
        Pattern("win", 4, later("Win"), later("Every hand that wins has this."), auto=True),
        Pattern("all-chow", 1, later("All Chow"), later("Five sequences and a pair."), "all-pong siete-pares back-to-back"),
        Pattern("all-pong", 1, later("All Pong"), later("Five triplets or kongs and a pair."), "siete-pares escalera paningit"),
        Pattern("escalera", 2, later("Escalera"), later("1 to 9 in one suit, as three sequences."), "siete-pares"),
        Pattern("siete-pares", 2, later("Siete Pares"), later("Seven pairs and a set."), f"all-down {_WAITS}"),
        Pattern("all-flush", 2, later("All Flush"), later("Only one suit.")),
        Pattern("all-up", 1, later("All Up"), later("No set was made with somebody's discard, apart from the winning tile."), "all-down"),
        Pattern("all-down", 1, later("All Down"), later("All five sets were open. Single counts as well."), adds="single"),
        Pattern("no-flowers", 1, later("No Flowers"), later("The winner had no flowers at all. Winds and dragons are flowers, too.")),
    ],
    _WON: [
        Pattern("single", 1, later("Single"), later("The winning tile completed the pair."), "back-to-back paningit"),
        Pattern("back-to-back", 1, later("Back to Back"), later("The hand waited with two pairs, and the winning tile made one of them a triplet."), "paningit all-down"),
        Pattern("paningit", 1, later("Paningit"), later("The winning tile was the middle one of a sequence."), "all-down"),
        Pattern("before-fifth", 4, later("Before the Fifth"), later("The hand was won before the fifth discard.")),
        Pattern("bisaklat", 4, later("Bisaklat"), later("East wins with the tiles that were dealt. Before the Fifth and All Up count as well."), _WAITS + " all-down", "before-fifth all-up", win="self-draw", east="winner"),
    ],
}, least=4, most=60, stays="draw", intro=(
    (later("Everyone holds 16 tiles, so a hand that wins has five sets and a pair. Winds and dragons are flowers."), {}),
    (later("All three pay the hand's points. Whoever discarded the winning tile pays twice as much, and if the winner drew it, everybody does."), {}),
    (later("Some things are paid at once, whoever wins. Each of the others pays 2 for a concealed kong (secret) or a triplet that's added to (sagasa), and 1 for a kong with somebody's tile (kang), for thirteen flowers, or for having no flowers after the deal."), {}),
    (later("East deals again after winning, or if nobody won."), {}),
))

SICHUAN = Game("sichuan", "fan", {
    later("The hand"): [
        Pattern("all-triplets", 1, later("All Triplets"), later("Four triplets or kongs and a pair."), "seven-pairs root", example="222m 666p 888p 333m | 44p"),
        Pattern("golden-wait", 1, later("Golden Wait"), later("All four sets are open, and only one tile was left in the hand. All Triplets counts as well."), "seven-pairs root", "all-triplets"),
        Pattern("one-suit", 2, later("One Suit"), later("All the tiles are of one suit."), example="123m 345m 678m 999m 22m"),
        Pattern("seven-pairs", 2, later("Seven Pairs"), later("Seven pairs instead of sets."), "kong win-on-kong", example="22m 55m 88p 66p 33m 44p 11p"),
        Pattern("kong", 1, later("Kong"), later("Each kong in the winner's hand."), most=4, example="5555p"),
        Pattern("root", 1, later("Root"), later("All four of a tile, without having made a kong of them. Each counts."), most=3, example="345m 555m"),
    ],
    _WON: [
        Pattern("win-on-kong", 1, later("Win on Kong"), later("The winning tile was the one drawn after a kong."), "last-tile", "kong", win="self-draw"),
        Pattern("after-a-kong", 1, later("Shot after a Kong"), later("The winning tile was discarded right after making a kong. That kong isn't paid."), "robbing-a-kong", win="discard"),
        Pattern("robbing-a-kong", 1, later("Robbing a Kong"), later("Somebody was adding the winning tile to an open triplet."), "last-tile", win="discard"),
        Pattern("last-tile", 1, later("Last Tile of the Wall"), later("The last tile of the wall, or the discard after it.")),
    ],
}, least=0, most=SICHUAN_MOST, stays="first", sums=((("kong", "root"), 4),), intro=(
    (later("There are only numbers, and no sequences are taken from others. Everyone chooses a suit to do without, and has to throw its tiles first."), {}),
    (later("The numbers are fan. A hand without any is worth 1 point, and each fan doubles that, up to 16 points for 4 fan."), {}),
    (later("After somebody has won, the others play on until three have won or the wall runs out. Whoever discarded the winning tile pays. If the winner drew it, everyone who still plays pays the points and 1 more."), {}),
    (later("Kongs are paid at once: 2 points by everyone for a concealed one, 2 by whoever discarded the tile, and 1 by everyone for a triplet that's added to."), {}),
    (later("If the wall runs out, those who aren't ready give back what they got for kongs, and pay those who are what their hands could have been worth. Whoever still has the suit they had to throw pays 16 to each of the others instead."), {}),
))


def _card(n: int, points: int, name: str, note: str, example: str) -> Pattern:
    return Pattern(f"card-{n}", points, name, note, " ".join(f"card-{other}" for other in range(1, 13) if other != n), example=example)


AMERICAN = Game("american", "points", {
    later("Numbers in a row"): [
        _card(1, 25, later("Wide Stairs"), later("One suit, any five numbers in a row."), "11m 222m 333m 444m 555m"),
        _card(2, 25, later("Two Stairs"), later("Two suits, any four numbers in a row."), "1111m 222m 333p 4444p")],
    later("Even numbers"): [
        _card(3, 30, later("Even with a Flower"), later("Three suits, and any flower."), "1r 222m 444p 666s 8888s"),
        _card(4, 30, later("Even Crossing"), later("Three suits."), "44p 666p 44s 666s 8888m")],
    later("Odd numbers"): [
        _card(5, 30, later("Odd Going Down"), later("Two suits."), "111m 333m 5555m 77p 99p"),
        _card(6, 25, later("Three Pillars"), later("One suit and its dragon: red goes with characters, white with dots, and green with bamboo."), "1111m 5555m 9999m 77z")],
    later("Winds and dragons"): [
        _card(7, 40, later("Four Corners"), later("A pair of each wind, and any two dragons."), "11z 22z 33z 44z 555z 666z"),
        _card(8, 35, later("Dragons in Four Winds"), later("One of each wind, all three dragons, and any flower."), "1r 1z 2z 3z 4z 555z 666z 777z")],
    later("The same number"): [
        _card(9, 25, later("Three Siblings"), later("Any number in three suits, any dragon and any wind."), "333m 333p 333s 666z 11z"),
        _card(10, 30, later("Fives in the Garden"), later("Any four flowers, and fives in three suits."), "1r 2r 1b 2b 555p 555s 5555m")],
    later("Singles and pairs"): [
        _card(11, 50, later("Even Pairs"), later("Two suits. It has to be concealed, and can't have jokers."), "22m 44m 66m 88m 22p 44p 66p"),
        _card(12, 50, later("Around the Table"), later("Any flower, each wind and dragon, and each 1 and 9. It has to be concealed, and can't have jokers."), "1r 1z 2z 3z 4z 5z 6z 7z 1m 9m 1p 9p 1s 9s")],
    later("Jokers"): [
        Pattern("no-joker", 2, later("No Joker"), later("A hand without any joker is worth twice as much. Not for the two hands of singles and pairs, which can't have jokers."), "card-11 card-12")],
}, least=1, most=500, intro=(
    (later("A hand only wins if it's on a card that everyone plays with. This is the practice card of mahyong.club. With another card, such as the yearly ones, type the points of the hand."), {}),
    (later("Jokers can take the place of any tile in a set of three or more."), {}),
    (later("All three pay the hand's points. Whoever discarded the winning tile pays twice as much, and if the winner drew it, everybody does."), {}),
))

GAMES = {game.key: game for game in (HONG_KONG, SICHUAN, TAIWAN, FILIPINO, AMERICAN)}
NAMES = {"hong-kong": "Hong Kong", "sichuan": "Sichuan", "taiwan": "Taiwan", "filipino": later("Filipino"), "american": later("American")}
