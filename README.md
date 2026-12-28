# MahjongNet

Software for running mahjong tournaments: seating, scoring and live leaderboards, on servers that federate over
ActivityPub. It's made for phones first, in English and Bahasa Indonesia.

**So far there's only the scoring for Zung Jung.** There's no website yet.

## Try the scoring

You need Python 3.11 or newer. On Linux and macOS, write `.venv/bin` for `.venv/Scripts`.

```
python -m venv .venv
.venv/Scripts/python -m pip install -e .[dev]
.venv/Scripts/python -m mahjongnet patterns
.venv/Scripts/python -m mahjongnet score 70 --winner 1 --discarder 2
.venv/Scripts/python -m mahjongnet score mixed-one-suit value-honor:2 --winner 1
.venv/Scripts/python -m pytest
```

Put `--language id` right after `mahjongnet` for Bahasa Indonesia. The translation is a draft.

## How it's organized

| File | What it does |
|---|---|
| `mahjongnet/scoring/zung_jung.py` | The 44 patterns, what a hand is worth, and who pays |
| `mahjongnet/scoring/standings.py` | Match points, penalties, ranking and ties |
| `mahjongnet/lang/` | Translations |

The rules are [Zung Jung 3.3](https://zj-mahjong.info/zj33_rules_eng.html) by Alan Kwan. Ranking by square roots follows
the [Zung Jung Movement's tournament rules](https://zungjungmovement.org/tournament-rules/). This project isn't
connected to either.

## License

Public domain, under the [Unlicense](LICENSE).
