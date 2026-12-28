"""For people who don't know ORAMA 108's patterns by name: which ones come up often, what each looks like, and what the tiles don't show."""

from __future__ import annotations

from ..lang import later

# The form for a hand shows these first, and the others when they're asked for.
COMMON = ("all-sequences", "all-triplets", "mixed-flush", "pure-sequence", "seven-pairs", "all-flush")

# A whole hand. What's after the | could be anything else. tests/test_orama_tiles.py checks that each has its pattern.
EXAMPLES = {
    "all-sequences": "234m 678m 345p 567s 99p",
    "all-triplets": "222m 666m 333p 888s | 55p",
    "mixed-flush": "123m 567m 888m 222z 55m",
    "pure-sequence": "123p 456p 789p | 234m 66s",
    "mixed-terminals": "111m 999p 111s 222z 99m",
    "small-three-dragons": "555z 666z 77z | 234m 678p",
    "seven-pairs": "22m 55m 88p 66p 33s 44s 11z",
    "all-flush": "123m 456m 678m 999m 22m",
    "big-three-dragons": "555z 666z 777z | 234m 88p",
    "all-honors": "111z 222z 555z 666z 77z",
    "all-terminals": "111m 999p 111s 999m 11p",
    "small-four-winds": "111z 222z 333z 44z | 234m",
    "big-four-winds": "111z 222z 333z 444z | 88p",
    "thirteen-orphans": "119m 19p 19s 1234567z",
    "nine-gates": "11123455678999s",
    "all-kongs": "2222m 8888s 5555p 1111z | 44m",
    "red-dragon": "777z | 234m 678m 345p 99s",
    "white-dragon": "555z | 234m 678m 345p 99s",
    "green-dragon": "666z | 234m 678m 345p 99s",
    "table-wind": "111z | 234m 678m 345p 99s",
    "seat-wind": "222z | 234m 678m 345p 99s",
    "pair-of-2-or-8": "88s | 234m 678m 345p 555s",
}

NOTES = {
    "all-sequences": later("Four sequences. The pair can't be dragons, the table's wind or the winner's own."),
    "all-triplets": later("Four triplets or KANG."),
    "mixed-flush": later("One suit, and winds or dragons."),
    "pure-sequence": later("1-2-3, 4-5-6 and 7-8-9 of the same suit."),
    "mixed-terminals": later("Only 1s, 9s, winds and dragons."),
    "small-three-dragons": later("Triplets of two dragons, and a pair of the third."),
    "seven-pairs": later("Seven pairs. Four of the same tile are two of them."),
    "all-flush": later("Every tile is of the same suit, without winds and dragons."),
    "big-three-dragons": later("Triplets of all three dragons."),
    "all-honors": later("Every tile is a wind or a dragon."),
    "all-terminals": later("Every tile is a 1 or a 9."),
    "small-four-winds": later("Triplets of three winds, and a pair of the fourth."),
    "big-four-winds": later("Triplets of all four winds."),
    "thirteen-orphans": later("Every 1, 9, wind and dragon once, and one of them twice."),
    "nine-gates": later("1-1-1-2-3-4-5-6-7-8-9-9-9 of one suit, and one more tile of it. Without open sets or KANG."),
    "all-kongs": later("Four KANG, concealed or not."),
    "closed-hand": later("No open sets. Only the winning tile was somebody's discard."),
    "all-from-wall": later("No open sets, and the winning tile with ZI-MO too."),
    "table-wind": later("A triplet or KANG of the table's wind, which changes every four hands. Here it's East."),
    "seat-wind": later("A triplet or KANG of the wind that the winner had in this hand. Here it's South."),
    "red-dragon": later("A triplet or KANG of red dragons."),
    "white-dragon": later("A triplet or KANG of white dragons."),
    "green-dragon": later("A triplet or KANG of green dragons."),
    "pair-of-2-or-8": later("The pair is of 2s or 8s, in any suit."),
}

# Jokers and flowers, which the form asks for by themselves.
BONUS_NOTES = {
    "self-drawn": later("They drew the winning tile themselves."),
    "joker": later("Each joker, unless one of the next three counts."),
    "no-joker": later("The winning hand has no joker. It doesn't count with seven pairs."),
    "joker-pair": later("Two jokers together are the hand's pair."),
    "joker-triplet": later("Three jokers together are one of the triplets."),
    "four-jokers": later("Nothing else counts for the jokers then."),
    "red-flower": later("Each red flower."),
    "seat-flower": later("Each flower with the number of the winner's seat: East is 1, South 2, West 3 and North 4."),
    "four-black-flowers": later("All four of the black flowers."),
    "four-red-flowers": later("All four of the red flowers. They don't count one by one then."),
    "eight-flowers": later("Nothing else counts for the flowers then."),
    "no-flowers-or-honors": later("The winner has no flower, and no wind or dragon in the hand."),
}
BONUS_EXAMPLES = {
    "red-flower": "1r", "seat-flower": "2r 2b", "four-black-flowers": "1b 2b 3b 4b", "four-red-flowers": "1r 2r 3r 4r", "eight-flowers": "1r 2r 3r 4r 1b 2b 3b 4b",
}
