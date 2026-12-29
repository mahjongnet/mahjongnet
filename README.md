# MahjongNet

Software for running mahjong tournaments: seating, scoring and live leaderboards, on servers that federate over
ActivityPub. It's made for phones first, in English and Bahasa Indonesia.

**It isn't ready for a real tournament yet.** So far you can:

- run a closed server, where clubs invite people and admins decide who can start a club, or one that's open to everyone
- start a club, give it a logo, and choose its organizers and referees
- create a tournament with Zung Jung, MCR, Riichi or ORAMA 108 rules, and choose how it's ranked
- paste in a list of players, who don't need accounts, and name substitutes; or let people sign up, with a waiting list
- make another tournament like an earlier one, with the same rules and players
- draw tables at random, by score, balanced or as a ladder, change seats, and start each round
- print a QR code for each table; the first player to scan it and pick their name enters that table's scores
- enter hands by their patterns or total, even while the phone has no connection. Or by their tiles, which can be
  read from a photo; flowers, dora and jokers have to be added by hand
- in ORAMA 108, note kongs, penalties and dead hands while a hand is played, or when it's over
- correct hands, with a history that everyone can see, point out mistakes, and give penalties
- follow a leaderboard that updates by itself, and look up past tournaments
- compare everyone's points from tournaments and casual games, on the whole server or in a club
- open a table for casual play, without a club or tournament: with people who have accounts and guests, changing who
  plays between hands, until whoever opened it, or somebody who runs the club it is for, ends the game
- give each person a profile with a picture, a description, a link and the games they played
- write private messages to people, or as an organizer to everyone in a club, each on their own. They aren't encrypted
- celebrate a rare or very big hand on everyone's phone and the big screen, and follow the points hand by hand in a graph
- collect every pattern you have won with, earn achievements, and see who's ahead between you and a friend
- plan the day with rounds and breaks. The timetable moves along when a round runs late, and shows which tables fall behind
- reveal third, second and first place on the big screen, and copy the seating or the results as a text for WhatsApp
- install the site as an app on a phone or computer, without an app store. This needs HTTPS

People on other servers, also on Mastodon, can follow clubs and players by their address, such as
`!jakarta@example.com`, and get their results: see [docs/federation.md](docs/federation.md).

## Screenshots

The club, the people and the results in them are made up.

![The big screen of a tournament, with the round's clock and the leaderboard](docs/screenshots/04-big-screen-leaderboard.png)

![Entering a Riichi hand step by step: who won, off whose tile, the yaku, the dora, and the payments](docs/screenshots/07-riichi-scoring-wizard.png)

| A tournament, as its organizer sees it | All tables of a round |
|---|---|
| ![A tournament's page with the clock, the organizer's buttons and the live leaderboard](docs/screenshots/01-organizer-tournament.png) | ![Eight tables with their scores, one of them with a flag for a mistake](docs/screenshots/02-organizer-round.png) |

| A club's leaderboard | Results to share |
|---|---|
| ![Points of a club's players from tournaments and casual games](docs/screenshots/05-club-leaderboard.png) | ![A picture with the final results of a tournament](docs/screenshots/11-shareable-results.png) |

![On phones: signing up, the live leaderboard, and a table's scores](docs/screenshots/12-live-on-every-phone.png)

<details><summary>More screenshots</summary>

**Reading tiles from a photo, and the yaku with examples**

![A hand's tiles read from a photo, and the list of yaku](docs/screenshots/08-score-from-a-photo.png)

**Profile and statistics**

![A player's profile, win rate, best hand and favorite patterns](docs/screenshots/09-player-statistics.png)

**Any color, day or night, in English or Bahasa Indonesia**

![A club's page in four looks, one of them in Bahasa Indonesia](docs/screenshots/13-your-colors-day-or-night.png)

**Seating on the big screen**

![The big screen with who sits at which table](docs/screenshots/03-big-screen-seating.png)

**A club's page**

![A club with its tournaments and the people who run it](docs/screenshots/06-club-page.png)

**QR codes for the tables**

![Codes to print, one for each table](docs/screenshots/10-table-qr-codes.png)

</details>

## Try it

You need Python 3.11 or newer. On Linux and macOS, write `.venv/bin` for `.venv/Scripts`.

```
python -m venv .venv
.venv/Scripts/python -m pip install -e .[dev]
.venv/Scripts/python -m mahjongnet serve
```

Open http://localhost:8000 and create the first account, which is the server's admin.

To check scoring from the command line (put `--language id` right after `mahjongnet` for Bahasa Indonesia):

```
.venv/Scripts/python -m mahjongnet patterns
.venv/Scripts/python -m mahjongnet score 70 --winner 1 --discarder 2
.venv/Scripts/python -m mahjongnet score mixed-one-suit value-honor:2 --winner 1
```

Run the tests with `.venv/Scripts/python -m pytest`.

## Run it for others

1. Copy `config.example.toml` to `config.toml`. Set `base_url` to your `https://` address (a domain name always gets https) and `proxy_headers` to true. **The address can't change** once other servers have seen yours.
2. Put a web server that does HTTPS, such as Caddy or nginx, in front of it.
3. Run one server process only, and back up the database file regularly.

When a new version changes the database, it first saves a copy beside it, such as
`mahjongnet.db.version-4.2026-12-28-193000.bak`. To go back, stop the server, put that file in the place of `mahjongnet.db`,
delete `mahjongnet.db-wal` and `mahjongnet.db-shm` if they're there, and run the older version.

The QR codes contain `base_url`, so it has to be right before you print them, and phones have to be able to reach it.
Without HTTPS, phones still keep new hands while the connection is gone, but can't reload the page until it's back.

### Who can join

A server is closed at first. The admin sends people a link that lets them start a club (Settings, Invitations and people),
and each club's organizers invite their own players, referees and organizers. A club's members can also
invite others to the club, and everyone with an account can invite others to the server; `open_invites = false` in `config.toml` stops that, and the links they've made. Following a tournament never needs an account.

To let everyone in, set these in `config.toml`:

- `open_signups = true`: anyone can make an account
- `open_clubs = true`: everyone with an account can start clubs

**If you ran an earlier version**, your server was open and now closes unless you set these. Accounts and clubs stay as they are.

An admin of the server can change every game, tournament, club and profile on it, but has to confirm first that they want to use
those powers. They then stay on for an hour in that browser. Corrected hands say when an admin did it, and the server's log has the rest.
Private messages stay private.

Their admin page, `/admin/overview`, has the people, permissions, clubs and settings of the site. For somebody who forgot their password it makes a
link, also as a QR code, with which they choose a new one. It works once, for three days.

Commands: `python -m mahjongnet make-admin NAME` and `python -m mahjongnet reset-password NAME`.

## How it's organized

| Where | What it does |
|---|---|
| `mahjongnet/scoring/zung_jung.py` | The 44 patterns, what a hand is worth, and who pays |
| `mahjongnet/scoring/orama.py` | The same for ORAMA 108: 35 patterns, kongs and fouls |
| `mahjongnet/scoring/mcr.py`, `riichi.py` | MCR, and Riichi with its repeats, counters, riichi bets, uma and oka |
| `mahjongnet/scoring/examples.py` | What each Zung Jung pattern looks like, and which are common |
| `mahjongnet/scoring/deals.py` | Whose deal it is, and what's on the table before each hand |
| `mahjongnet/scoring/standings.py` | Match points, penalties, ranking and ties |
| `mahjongnet/seating.py` | Drawing the tables |
| `mahjongnet/tournaments.py`, `clubs.py`, `accounts.py`, `invites.py` | What people can do, and who may do it |
| `mahjongnet/scoring/*tiles.py`, `static/*tiles.js` | Finding the patterns of a hand from its tiles, on the server and the phone |
| `mahjongnet/static/vision.js`, `vision.bin` | Reading tiles in a photo, on the phone. See `tools/vision` |
| `mahjongnet/play.py` | Codes, scorers, hands, corrections, flags and penalties |
| `mahjongnet/casual.py` | Casual play: one table, whose players can change |
| `mahjongnet/watching.py` | What's being played now, and the log of finished games. Both are public |
| `mahjongnet/static/zung_jung.js`, `mcr.js`, `riichi.js`, `orama.js` | The same scoring for the phone. Tests compare both, if Node.js is there |
| `mahjongnet/rankings.py`, `statistics.py`, `achievements.py` | Everyone's points from finished games, how somebody plays, and what they've achieved |
| `mahjongnet/grand.py` | Hands to celebrate, and the graph of a game's points |
| `mahjongnet/timetable.py`, `pace.py` | The timetable of a tournament's day, and which tables are falling behind |
| `mahjongnet/web/`, `templates/`, `static/` | The pages |
| `mahjongnet/guests.py` | Giving a guest's old results to the account that they have by now |
| `mahjongnet/web/sharing.py`, `static/share.js` | The picture of a game's results, and texts for WhatsApp |
| `mahjongnet/templates/screen.html`, `static/screen.js` | A tournament's big screen: the clock, the seating and the leaderboard on a TV |
| `mahjongnet/apikeys.py`, `web/api_routes.py` | The API for other programs: see [docs/api.md](docs/api.md) |
| `mahjongnet/ap/`, `following.py` | Talking with other servers: see [docs/federation.md](docs/federation.md) |
| `mahjongnet/lang/` | Translations. The Indonesian one is a draft |

The rules are [Zung Jung 3.3](https://zj-mahjong.info/zj33_rules_eng.html) by Alan Kwan. Ranking by square roots follows
the [Zung Jung Movement's tournament rules](https://zungjungmovement.org/tournament-rules/). ORAMA 108
is PB ORAMA's "Peraturan Poin 108", championship version 2026, as summed up by
[Mahyong.club](https://mahyong.club/wiki/Orama_108) and [majiang.id](https://majiang.id/aturan/olahraga-orama/). MCR follows the [rulebook of 2006](https://mahjong.dk/hubfs/Mahjong%20documents/MCR/MCR_Rulebook_2006.pdf), and Riichi the
[rules of the European Mahjong Association, 2025](https://mahjong.dk/hubfs/Mahjong%20documents/Riichi/Riichi_Rulebook_2025_v1.1.pdf). This project isn't connected to any of them.

## License

Copyright (C) 2026 the MahjongNet contributors. MahjongNet is free software under the
[GNU Affero General Public License](LICENSE), version 3 or later, with the additional terms in [NOTICE](NOTICE). In short:

- You can use, change and share it, also for money.
- If you share a changed version, **or run one as a server for others**, its users have to be able to get its source code
  under the same license.
- Keep the credit to MahjongNet and its authors, in the source and at the bottom of the pages, and say that your version
  is a different one.

If you run a changed version, set `source_url` in `config.toml` to where its source code is. Every page links to it.

This summary isn't the license; the two files are. Versions up to commit `b1e6a43` were released into the public domain
under the Unlicense, and that can't be taken back for them.
