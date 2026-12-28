"""The command line. For now it's for checking the scoring by hand."""

from __future__ import annotations

import argparse
import sys

from .errors import ScoreError
from .lang import catalogs, tr, using
from .scoring import zung_jung as zj


def _hand(words: list[str]) -> int | dict[str, int]:
    if len(words) == 1 and words[0].isdecimal():
        return int(words[0])
    hand: dict[str, int] = {}
    for word in words:
        key, _, times = word.partition(":")
        if times and not times.isdecimal():
            raise ScoreError(tr("There's no pattern called “{name}”.", name=word))
        hand[key] = hand.get(key, 0) + int(times or 1)
    return hand


def _patterns() -> None:
    for p in zj.PATTERNS.values():
        print(f"{p.number:<6} {p.points:>3}  {p.key:<30} {tr(p.name)} ({p.chinese})")


def _score(args) -> None:
    responsible = args.responsible or "discarder"
    win = zj.Win(args.winner - 1, _hand(args.hand), args.discarder and args.discarder - 1,
                 responsible if responsible in ("discarder", "nobody") else int(responsible) - 1)
    options = zj.Options(args.minimum, args.listed_limit)
    changes = zj.settle(win, options)
    value = zj.value_of(win, options)
    print(tr("Hand value: {n}", n=value.points))
    if value.missing:
        print(tr("Such a hand always has these too: {names}", names=", ".join(tr(zj.PATTERNS[key].name) for key in value.missing)))
    for seat, change in enumerate(changes, 1):
        print(tr("Player {n}: {points}", n=seat, points=f"{change:+}"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mahjongnet", description="Mahjong tournaments. For now, only Zung Jung scoring.")
    parser.add_argument("--language", choices=list(catalogs()), default="en")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("patterns", help="list the Zung Jung patterns")
    score = commands.add_parser("score", help="work out who pays what for a Zung Jung hand")
    score.add_argument("hand", nargs="+", help="its value, or its patterns, such as mixed-one-suit value-honor:2")
    score.add_argument("--winner", type=int, choices=range(1, 5), required=True)
    score.add_argument("--discarder", type=int, choices=range(1, 5), help="leave out for a self-draw")
    score.add_argument("--responsible", choices=["1", "2", "3", "4", "nobody"], help="if it isn't the discarder")
    score.add_argument("--minimum", type=int, choices=(0, 5), default=0)
    score.add_argument("--listed-limit", choices=("full", "capped"), default="full")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):                          # Windows consoles may not be set to UTF-8
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    with using(args.language):
        try:
            _patterns() if args.command == "patterns" else _score(args)
        except ScoreError as e:
            sys.exit(e.message)
