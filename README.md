# MahjongNet

Software for running mahjong tournaments: seating, scoring and live leaderboards, on servers that federate over
ActivityPub. It's made for phones first, in English and Bahasa Indonesia.

**It isn't ready for a real tournament yet.** So far you can:

- run a closed server, where clubs invite people and admins decide who can start a club, or one that's open to everyone
- start a club, give it a logo, and choose its organizers and referees
- create a tournament with Zung Jung, MCR, Riichi or ORAMA 108 rules, and choose how it's ranked
- paste in a list of players, who don't need accounts, and name substitutes; or let people sign up, with a waiting list
- make another tournament like an earlier one, with the same rules and players
- draw tables so that everyone meets as many new opponents as possible, by score, balanced or as a ladder, change seats, and start each round
- print a QR code for each table; the first player to scan it and pick their name enters that table's scores
- enter hands by their patterns or total, even while the phone has no connection. Or by their tiles, which can be
  read from a photo; flowers, dora and jokers have to be added by hand
- in ORAMA 108, note kongs, penalties and dead hands while a hand is played, or when it's over
- correct hands, with a history that everyone can see, point out mistakes, and give penalties
- follow a leaderboard that updates by itself, and look up past tournaments
- compare everyone's points from tournaments and casual games, on the whole server or in a club
- open a table for casual play, without a tournament, for any club or none: with people who have accounts and guests, changing who
  plays between hands, until whoever opened it, or somebody who runs the club it is for, ends the game. Whoever opened it can hand it over
- play casual games with Hong Kong, Sichuan, Taiwan, Filipino or American rules, too
- give each person a profile with a picture, a description, a link and the games they played
- write private messages to people, or as an organizer to everyone in a club, each on their own. They aren't encrypted
- celebrate a rare or very big hand on everyone's phone and the big screen, and follow the points hand by hand in a graph
- collect every pattern you have won with, earn achievements, and see who's ahead between you and a friend
- play some rounds and then a cutoff, after which the best 4, 8, 16 or 32 play on until the final, with other hands and minutes if they like, or play a knockout from the first round (with a kind for
  128 players or more), with a second chance for those who are out
- keep a club calendar of tournaments and game nights, where people say whether they're coming. Game nights can repeat by themselves.
  Clubs can invite each other to them, and tables that are opened from a game night's page are listed there with their scores
- set up a tournament step by step, with help for choosing its format, and see everything once more before it's created
- keep a list of venues with their opening hours and fees, choose one for a game, and see those in your own or your club's city first.
  Each venue has an owner who looks after its page
- hold seasons in a club, each with a leaderboard from zero and a champion
- comment on tournaments, casual games and game nights, and react to them. Clubs can turn that off
- get notifications on a phone or computer: your table, reminders, messages and comments. This needs HTTPS
- let people from other MahjongNet servers sign up for a tournament, and keep a leaderboard together with servers that the admins choose
- take back the last hand for ten minutes, if it was a mistake
- look at a club's statistics, and at the hall of fame with the records of a club or the whole server
- plan the day with rounds and breaks. The timetable moves along when a round runs late, and shows which tables fall behind
- follow everything on a phone, too: the clock, all tables, who sits where and the leaderboard, with a friend's table on top,
  or one table large
- reveal third, second and first place on the big screen, and copy the seating or the results as a text for WhatsApp
- install the site as an app on a phone or computer, without an app store. This needs HTTPS

People on other servers, also on Mastodon, can follow clubs and players by their address, such as
`!jakarta@example.com`, and get their results: see [docs/federation.md](docs/federation.md).

## Screenshots

There are more of these on the page `/tour` of every server, in English and Bahasa Indonesia. The people, the clubs and
the results in them are made up.

![The big screen of a tournament, with the clock, who sits where, and arrows for who moved up or down](mahjongnet/static/tour/big-screen.webp)

**Score a hand in a few taps**

| Tap who won | Tap the yaku | Check who pays, and save |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/score-winner.webp" alt="The four players, one of them chosen as the winner" width="250"> | <img src="mahjongnet/static/tour/score-yaku.webp" alt="The yaku to choose from, each with an example in tiles" width="250"> | <img src="mahjongnet/static/tour/score-payments.webp" alt="A haneman, with what each player pays or gets" width="250"> |

**Every big hand gets its moment**

| A rare hand is celebrated | How the game went | Achievements to earn |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/celebration.webp" alt="Daisangen in big letters over the page, with the tiles and confetti" width="250"> | <img src="mahjongnet/static/tour/graph.webp" alt="A graph with each player's points after every hand" width="250"> | <img src="mahjongnet/static/tour/achievements.webp" alt="Achievements with stars and how far the next one is" width="250"> |

| Collect every pattern | You against a friend | How you really play |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/collection.webp" alt="The patterns that a player has won with, and those that are missing" width="250"> | <img src="mahjongnet/static/tour/rivals.webp" alt="Two players compared: games, hands won and best hands" width="250"> | <img src="mahjongnet/static/tour/statistics.webp" alt="A player's win rate, average hand and places at the table" width="250"> |

**Run the whole day from your phone**

![A round's tables with their scores, a call for a referee, and a table that falls behind](mahjongnet/static/tour/round.webp)

| Sign-up | Who's here, and who has paid | A timetable that moves along |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/signup.webp" alt="A tournament's page with the places left and a sign-up form" width="250"> | <img src="mahjongnet/static/tour/check-in.webp" alt="The list of players with buttons for who arrived and who paid" width="250"> | <img src="mahjongnet/static/tour/timetable.webp" alt="The day's rounds with new times, because it runs late" width="250"> |

**The whole hall in your pocket**

| Keep a friend's table on top | Who sits where | One table, large |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/live.webp" alt="A round on a phone, with the clock and a friend's table above the others" width="250"> | <img src="mahjongnet/static/tour/live-names.webp" alt="The players by name, with their tables and winds" width="250"> | <img src="mahjongnet/static/tour/live-table.webp" alt="The four players around a table with their scores, and the last hand" width="250"> |

**End with a drum roll**

![The award ceremony on the big screen, with first, second and third place and confetti](mahjongnet/static/tour/ceremony.webp)

**Club game nights and seasons**

| A calendar for the club | Who's coming | A new season |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/calendar.webp" alt="A month with the club's game nights and tournaments" width="250"> | <img src="mahjongnet/static/tour/night.webp" alt="A game night that repeats every week, with who is coming" width="250"> | <img src="mahjongnet/static/tour/season.webp" alt="The leaderboard of a club's season" width="250"> |

| Champions and records | Comments and reactions | How much the club plays |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/hall.webp" alt="The season's champion, the highest hand and other records" width="250"> | <img src="mahjongnet/static/tour/comments.webp" alt="Comments and reactions under a tournament" width="250"> | <img src="mahjongnet/static/tour/club-statistics.webp" alt="Tables, hands and players of a club, and tables each month" width="250"> |

**Play with other servers**

| A tournament on another server | One leaderboard for several servers |
|:---:|:---:|
| <img src="mahjongnet/static/tour/elsewhere.webp" alt="A tournament on another server, with the player's place on its list" width="250"> | <img src="mahjongnet/static/tour/together.webp" alt="A leaderboard with players of this server and of another" width="250"> |

<details><summary>More screenshots</summary>

**A tournament, as its organizer sees it**

![A tournament's page with the clock, the organizer's own table, the way to the round, and who's at the top](mahjongnet/static/tour/organizer.webp)

**A club's leaderboard, and results to share**

![Points of a club's players from tournaments and casual games](mahjongnet/static/tour/club-leaderboard.webp)

<img src="mahjongnet/static/tour/results.webp" alt="A picture with the final results of a tournament" width="500">

**Tiles read from a photo, and the yaku with examples**

| The tiles from a photo | The yaku |
|:---:|:---:|
| <img src="mahjongnet/static/tour/photo.webp" alt="A hand's tiles read from a photo" width="250"> | <img src="mahjongnet/static/tour/yaku.webp" alt="Yaku explained, with tiles" width="250"> |

**Any color, day or night**

| Night mode | Any color | Your color at night |
|:---:|:---:|:---:|
| <img src="mahjongnet/static/tour/look-night.webp" alt="A club's page in green at night" width="250"> | <img src="mahjongnet/static/tour/look-pink.webp" alt="A club's page in pink" width="250"> | <img src="mahjongnet/static/tour/look-blue.webp" alt="A club's page in blue at night" width="250"> |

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
3. Run one server process only, and keep backups somewhere else: see below.

### Backups

Every night the server puts a checked copy of the database into the folder `mahjongnet-backups` beside it (`backups` in `config.toml`
names another one). It keeps the last 7, then one for each of 4 weeks and 12 months. That doesn't help if the disk breaks, so
**download one regularly**: Admin page, Backups. Keep a copy of `config.toml`, and of `mahjongnet.secret` if there is one, too.

To make one now, or to put one back, run these where `config.toml` is, as the user that runs the server:

```
.venv/bin/python -m mahjongnet backup
.venv/bin/python -m mahjongnet restore FILE
```

`restore` shows what's in the file and asks before it changes anything. The server has to be stopped for it. It also opens files that were locked with a
password, and keeps a copy of the database from before.

When a new version changes the database, it first saves a copy beside it, such as
`mahjongnet.db.version-4.2026-12-28-193000.bak`. To go back, stop the server, put that file in the place of `mahjongnet.db`,
delete `mahjongnet.db-wal` and `mahjongnet.db-shm` if they're there, and run the older version.

The QR codes contain `base_url`, so it has to be right before you print them, and phones have to be able to reach it.
Without HTTPS, phones still keep new hands while the connection is gone, but can't reload the page until it's back.

### Who can join

A server is closed at first. The admin sends people a link that lets them start a club (Settings, Invitations and people),
and each club's organizers invite their own players, referees and organizers. A club's members can also
invite others to the club, and everyone with an account can invite others to the server; `open_invites = false` in `config.toml` stops that, and the links they've made. Each club chooses in its settings who can add and invite people, and whether others can ask to join or join freely. Admins can add or remove anybody. Following a tournament never needs an account.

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
| `mahjongnet/scoring/variants.py` | Hong Kong, Sichuan, Taiwan, Filipino and American mahjong, for casual games |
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
| `mahjongnet/nights.py`, `club_statistics.py` | A club's calendar with its game nights, and how much is played there |
| `mahjongnet/records.py`, `seasons.py` | The hall of fame, and a club's seasons |
| `mahjongnet/comments.py` | Comments and reactions |
| `mahjongnet/push.py`, `static/notify.js` | Notifications on phones and computers |
| `mahjongnet/chores.py` | What's done in the background now and then |
| `mahjongnet/elsewhere.py`, `partners.py` | Tournaments on other servers, and leaderboards together with them |
| `mahjongnet/timetable.py`, `pace.py` | The timetable of a tournament's day, and which tables are falling behind |
| `mahjongnet/web/`, `templates/`, `static/` | The pages |
| `mahjongnet/guests.py` | Giving a guest's old results to the account that they have by now |
| `mahjongnet/web/sharing.py`, `static/share.js` | The picture of a game's results, and texts for WhatsApp |
| `mahjongnet/templates/screen.html`, `static/screen.js` | A tournament's big screen: the clock, the seating and the leaderboard on a TV |
| `mahjongnet/templates/live*.html`, `static/live.js` | The same on a phone, and one table by itself |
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
