"""For people who don't know Zung Jung's patterns by name: which ones come up often, and what each looks like."""

from __future__ import annotations

from ..lang import later

# The form for a hand shows these first, and the others when they're asked for.
COMMON = ("all-sequences", "concealed-hand", "no-terminals", "two-identical-sequences", "three-similar-sequences", "nine-tile-straight",
          "mixed-one-suit", "all-triplets", "two-concealed-triplets", "one-kong")

# A whole hand. What's after the | could be anything else. tests/test_tiles.py checks that each has its pattern.
EXAMPLES = {
    "all-sequences": "234m 678m 345p 567s | 99p",
    "concealed-hand": "234m 567m 345p 888s 22p",
    "no-terminals": "234m 678m 345p 555s 66p",
    "mixed-one-suit": "123m 567m 888m 222z 55m",
    "pure-one-suit": "123m 456m 678m 999m 22m",
    "nine-gates": "11123455678999s",
    "small-three-dragons": "555z 666z 77z | 234m 678p",
    "big-three-dragons": "555z 666z 777z | 234m 88p",
    "small-three-winds": "111z 222z 33z | 234m 678p",
    "big-three-winds": "111z 222z 333z | 234m 88p",
    "small-four-winds": "111z 222z 333z 44z | 234m",
    "big-four-winds": "111z 222z 333z 444z | 88p",
    "all-honors": "111z 222z 555z 666z 77z",
    "all-triplets": "222m 666m 333p 888s | 55p",
    "two-concealed-triplets": "222m 888s | 345p 678p 55m",
    "three-concealed-triplets": "222m 666p 888s | 345p 55m",
    "four-concealed-triplets": "222m 666p 888s 333m | 55m",
    "one-kong": "2222m | 345p 678p 456s 99s",
    "two-kong": "2222m 8888s | 345p 678p 55m",
    "three-kong": "2222m 8888s 5555p | 678p 44m",
    "four-kong": "2222m 8888s 5555p 1111z | 44m",
    "two-identical-sequences": "234m 234m | 678p 456s 99s",
    "two-identical-sequences-twice": "234m 234m 678p 678p | 99s",
    "three-identical-sequences": "234m 234m 234m | 678p 99s",
    "four-identical-sequences": "234m 234m 234m 234m | 99s",
    "three-similar-sequences": "234m 234p 234s | 678m 99s",
    "small-three-similar-triplets": "333m 333p 33s | 678m 456s",
    "three-similar-triplets": "333m 333p 333s | 678m 55s",
    "nine-tile-straight": "123p 456p 789p | 234m 66s",
    "three-consecutive-triplets": "333m 444m 555m | 678p 22s",
    "four-consecutive-triplets": "333m 444m 555m 666m | 22s",
    "mixed-lesser-terminals": "123m 789p 999s 222z 11p",
    "pure-lesser-terminals": "123m 789p 999s 123s 11p",
    "mixed-greater-terminals": "111m 999p 111s 222z 99m",
    "pure-greater-terminals": "111m 999p 111s 999m 11p",
    "thirteen-terminals": "119m 19p 19s 1234567z",
    "seven-pairs": "22m 55m 88p 66p 33s 44s 11z",
}

# What the tiles don't show.
NOTES = {
    "concealed-hand": later("No open sets. The winning tile can be a discard."),
    "no-terminals": later("Only tiles from 2 to 8."),
    "mixed-one-suit": later("One suit, and winds or dragons."),
    "two-concealed-triplets": later("Not open, and not finished with a discard."),
    "three-concealed-triplets": later("Not open, and not finished with a discard."),
    "four-concealed-triplets": later("Not open, and not finished with a discard."),
    "mixed-lesser-terminals": later("A 1, a 9, a wind or a dragon in every set and the pair."),
    "pure-lesser-terminals": later("A 1 or a 9 in every set and the pair."),
    "final-draw": later("They drew the last tile there was."),
    "final-discard": later("They won on the last discard, after the last tile was drawn."),
    "win-on-kong": later("They drew the winning tile as the extra one for a kong."),
    "robbing-a-kong": later("They won on the tile that somebody was adding to an open triplet."),
    "blessing-of-heaven": later("East won with the first 14 tiles."),
    "blessing-of-earth": later("They won on East's very first discard."),
}


def tiles_of(group: str) -> list[str]:
    return [n + group[-1] for n in group[:-1]]


def example(key: str, examples: dict[str, str] = EXAMPLES) -> list[tuple[list[str], bool]]:
    """The groups of tiles in a pattern's example, and whether each belongs to the pattern."""
    found, _, others = examples.get(key, "").partition("|")
    return [(tiles_of(group), True) for group in found.split()] + [(tiles_of(group), False) for group in others.split()]
