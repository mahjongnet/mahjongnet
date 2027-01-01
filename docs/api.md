# The MahjongNet API

With it, other programs can do what the website does with games: read everything that's public, open casual tables, and enter scores.
Every MahjongNet server has it, at `/api/v1` below the server's address, such as `https://app.mahyong.club/api/v1`.

A list of all addresses that code generators understand is at `/api/v1/openapi.json`.

## Keys

What everyone can see on the website needs no key. For the rest, people make one under **Settings → Apps and API keys**, and send it
with each request:

    Authorization: Bearer mjn_…

The program then acts as that person. A key can be made to only read, or to only open casual games and change those. No key can use an admin's powers, read messages, or change a
profile or password. People can delete a key at any time, and a new password ends all of them; the answer is then `401`.

The page gives people the server and the key in one link, to copy or as a QR code:

    mahjongnet://connect#server=https%3A%2F%2Fapp.mahyong.club&key=mjn_…

An app can scan it, let people paste it, or register for `mahjongnet:` addresses, and then knows the server and the key. So one field is enough to sign
in: if what's pasted starts with `mahjongnet:`, take both from it. The part after `#` is encoded like a query string. Check with `GET /me` that it works. Keep the key where other apps can't read it, and never put it into an address.

## Signing in with one tap

For apps with a web address of their own. People only tap **Allow**, and are back in the app. Servers that have it say `"sign-in-link"` in the `features` of `GET /`.

1. Say where the browser comes back to, without a key. It can be any `http` or `https` address, also in a home network, but without a `#`:

       POST /sign-in   {"app": "Score App", "access": "games", "back": "https://scores.example.com/"}
       → {"secret": "…", "link": "https://app.mahyong.club/app/…", "expires_in": 600, …}

   `access` is `games`, to open casual games and enter scores in those, or `read`. A key that can do more has to be made under Settings.
2. Keep the `secret` in the browser, such as in `localStorage`, and open the `link`. The page shows the app's name, the host of `back`, and what it could do.
3. The browser comes back to `https://scores.example.com/#allowed=…`, or `#refused`. Send what's behind `allowed=` with the secret, within the ten minutes:

       POST /sign-in/key   {"secret": "…", "proof": "…"}
       → {"status": "allowed", "key": "mjn_…"}

   Without the right `proof`, the answer stays `waiting`. So nobody gets a key by sending their own link to somebody else: the proof only goes to the address
   that the page showed. Remove it from the address bar, and forget the secret.

The answer has a `code`, too, for the other way:

## Signing in with a code

For devices without a good browser, or if the app is on another device than the browser. Servers that have it say `"sign-in"` in the `features` of `GET /`.

1. Ask for a code, without a key:

       POST /sign-in   {"app": "Score App", "access": "games"}
       → {"secret": "…", "code": "WXKP-BTNR", "page": "https://app.mahyong.club/app", "expires_in": 600, "interval": 5}

2. Show the code and a link to the `page`. People type the code there, logged in, and allow it. The page takes no code from its address, so that nobody
   can be sent there with somebody else's.
3. Meanwhile, ask every `interval` seconds:

       POST /sign-in/key   {"secret": "…"}
       → {"status": "waiting"}, {"status": "refused"}, or once {"status": "allowed", "key": "mjn_…"}

   `404` means that the code is too old, or that the server was restarted: ask for a new one. Keep the `secret` to yourself.

`DELETE /me/key` signs out: it deletes the key that it's sent with. `GET /me` says in `key` what it can do: its `access` is `read`, `games` or `write`.
A key for `games` can enter, correct and remove hands, change seats, and end a game only if the game was opened with that same key. Otherwise the answer is `403`.

`GET /me` also has the person's `language`, such as `en` or `id`: the one in which they last used the website, so that an app can start in it. It's `null` if that isn't
known yet; then use the device's. Only their own key can read it. Servers that have it say `"language"` in `features`.

## In general

- Everything is JSON in UTF-8. Times are in UTC, such as `2026-12-29T12:00:00Z`.
- Mistakes have a status from 400 on, and `{"error": "…"}` with a text to show to people. It's in the language of the
  `Accept-Language` header, which can be `en` or `id`.
- `401`: no key, or one that doesn't work. `403`: they aren't allowed to. `409`: something changed in the meantime, so read it again.
  `429`: too many requests; `Retry-After` says for how many seconds to wait. The limit is 300 a minute.
- Lists have `page` and `more`. Ask for the next ones with `?page=2`.
- New fields can appear at any time, so ignore those that you don't know. Existing ones stay as they are in `/api/v1`.
- Web pages from anywhere can use it (CORS). Cookies are ignored.

## Reading

| Address | |
|---|---|
| `GET /` (without the slash) | The server: its name, version, rulesets, languages and `features`, which were added later |
| `GET /rulesets/{ruleset}` | `zung-jung`, `mcr`, `riichi`, `orama-108`, or one that only casual games have (feature `more-rulesets`): `hong-kong`, `sichuan`, `taiwan`, `filipino`, `american`. Its options, patterns and tiles |
| `GET /now` | What's being played now |
| `GET /log` | What's over |
| `GET /leaderboard?ruleset=&club=&by=&show=&page=` | `by`: `total`, `tournament` or `casual`. `show`: ranked by the `total` of the points or the `average` of a hand, which leaves out uma and oka |
| `GET /tournaments?finished=true` | Without `finished`: all of them |
| `GET /tournaments/{id}` | With its players, rounds, clock and leaderboard |
| `GET /tournaments/{id}/rounds/{n}/tables/{m}` | A table with its hands |
| `GET /games/{code}` | A casual game with its hands |
| `GET /people/{username}`, `…/games`, `…/statistics?ruleset=` | |
| `GET /clubs`, `GET /clubs/{name}` | |
| `GET /venues?q=`, `GET /venues/{id}` | Where people play. With a key, the nearest come first |
| `GET /me`, `GET /me/games` | Whose key it is. These need one |

To follow a game, ask again every few seconds, and send the `ETag` header of the last answer as `If-None-Match`. The answer is `304`
without a body until something changes.

## Casual games

| Address | |
|---|---|
| `POST /games` | Open a table |
| `POST /games/{code}/hands` | Enter a hand |
| `PUT /games/{code}/hands/{id}` | Correct one |
| `DELETE /games/{code}/hands/{id}?revision=1` | Remove one. It stays in the history |
| `POST /games/{code}/hands/{id}/restore?revision=2` | Put back the last hand, up to ten minutes after it was removed |
| `POST /games/{code}/seats` | `{"players": […]}`: who plays from the next hand on |
| `POST /games/{code}/end`, `…/reopen` | |

Only whoever opened a game can change it. `can_edit` says whether the key can. To open one:

```json
{"players": ["@budi", "@sari", "Joko", "Dewi"], "ruleset": "riichi", "options": {"uma": "20-10", "red_fives": "yes"},
 "club": "jakarta", "length": "east", "endings": ["sudden"], "draw": "no", "venue": 3}
```

`players` start with East. An `@` means an account, and anything else is a guest's name. Only `players` and `ruleset` are needed.
`club` can be any club on the server, also one that the key's owner isn't in. Its organizers can take the game out of it again.

`bots` says for which of the `players` a computer plays, such as `[1, 2, 3]`. They have to be guests, and have `"bot": true` in answers. Accounts that
are marked as bots don't have to be listed: they always are. A game with a bot stays at its address and in `/me/games`, but it isn't in `/now` and `/log`,
and doesn't count in leaderboards and statistics. It belongs to no club, so `club` is ignored. An older server refuses `bots`: only send it if `"bots"` is
in the `features` of `GET /`.

`POST /games/{code}/seats` takes `bots`, too, for guests who weren't in the game before. Once people have played a hand without bots, none can join.

An account is marked as a bot under Settings → Apps and API keys, or by an admin, and has `"bot": true` wherever it's shown (`"bot-accounts"` in `features`).
It can't be in clubs or play in tournaments.

A game that was opened from the page of a club's game night has its `title` and `url` as `event`.

`endings` are house rules for Riichi games with a length: `sudden` (another round if nobody has 30,000 points), `stop` (East may end the
game after winning the last hand in first place) and `below` (somebody below 0 ends it). A game's `over` says when one of them applies:
`target`, `stop` or `below`, or `played` after the last hand. The server doesn't end the game by itself: send `…/end`.

## Hands

Seats are numbered 0 to 3, and seat 0 is East in the first hand. In an answer, each hand has the `state` before it, and `next` is the
state for the next hand. Its `deals` says how often the deal has passed: East is seat `deals % 4`, and the wind of the round is
`deals // 4 % 4`. Riichi also has the counters and the bets on the table there.

To enter a hand, send

- `id`: 8 to 64 letters, digits or hyphens that your program makes up, such as a UUID. **Sending the same `id` again does no harm**, so
  after a lost connection just send the hand again.
- `seats`, only in casual games: the `id`s of the four players from the game's `players`, by seat. It says who really played, in case
  the players have changed since.
- the result.

The answer has the points of the hand as `value`, and what each seat gained or lost as `changes`. The server always works these out by itself.

Nobody won: `{"winner": null}`. Otherwise there's `winner`, and `discarder`, which is `null` if the winner drew the tile. Then one of

- `"patterns": {"all-triplets": 1}`: the keys come from `/rulesets/{ruleset}`, with how often each counts. The server refuses those that
  can't be in one hand.
- `"points": 60` (in Riichi `"han": 3, "fu": 30`)
- `"tiles"`: the server finds the patterns. `{"hand": ["1m", "2m", …], "melds": [{"kind": "triplet", "tile": "5z", "open": true}], "win": "2m"}`.
  `hand` has all the tiles that aren't in melds, with the winning one. Kinds are `sequence` (with its first tile), `triplet` and `kong`; only
  a kong can have `"open": false`. Tiles are `1m`–`9m` characters, `1p`–`9p` dots, `1s`–`9s` bamboo, and `1z`–`7z` East, South, West,
  North, white, green and red. What tiles don't show, such as a last tile or dora, is listed in `"lucky"`, once for each time.

| Ruleset | More fields |
|---|---|
| `zung-jung` | `responsible`: a seat, `"discarder"` or `"nobody"` |
| `mcr` | `fouls`: how many each seat made, such as `[0, 1, 0, 0]`. Tiles can have `flowers`: `1r`–`4r` are the red ones (spring, summer, autumn, winter) and `1b`–`4b` the black ones (plum, orchid, chrysanthemum, bamboo). They don't have to be in `lucky` then |
| `riichi` | `riichi`: the seats that declared it. `fu`: always together with `patterns`. `tenpai`: the seats, if nobody won. `chombo`: a seat, with `"winner": null`. `more`: `true` if somebody else also won on this tile; their hand comes next. `liable`: a seat |
| `orama-108` | `kongs`: `[concealed, open]` for each seat. `fouls`: penalties for each seat. `dead`: `true` or `false` for each seat. Tiles have `jokers`, `joker` and `flowers` (as in `mcr`) instead of `win` |
| `hong-kong` | `fan` instead of `points`. `liable`: the seat that pays a self-drawn win for all three |
| `taiwan` | `tai` instead of `points`, without the 3 points that every hand has |
| `filipino` | `at_once`: for each seat, what each of the others paid it at once, whoever won, such as `[2, 0, 0, 0]` for a secret |
| `american` | With another card than the practice card, `points`, already doubled for a hand without jokers |
| `sichuan` | `fan` instead of `points`. `paid_kongs`: `[{"seat": 0, "kind": "concealed"}, {"seat": 1, "kind": "discard", "from": 2}]`, those made since the last result; a kind is `concealed`, `added` or `discard`. Leave out one whose next discard won. See below |

`hong-kong`, `sichuan`, `taiwan`, `filipino` and `american` don't take `tiles`, and have no tournaments: `tournament_rulesets` in `GET /` has those that do.
The server adds patterns that follow from others, and for a self-drawn win.

In `sichuan` the others play on after somebody has won, so a hand has several results, one for each winner. It's over after the third, or with
`{"winner": null}` when the wall has run out. That one also has `ready`, what each seat's hand could have been worth in points (0 if it wasn't ready or has won already),
and `pigs`, the seats that still had the suit they had to throw. `"same_tile": true` says that somebody won on the same tile as the winner before.
In `state`, `out` are the seats that have won already. The seat that deals is `deals % 4` in every ruleset.

A correction is a whole new result, with the hand's `revision`. If somebody else was faster, the answer is `409`.

## Tournaments

Referees and organizers can enter and correct hands at all tables, with the same requests as above below
`/tournaments/{id}/rounds/{n}/tables/{m}`, and without `seats`. `POST …/done` finishes a table early.

If the players enter their scores themselves, one of them becomes the table's scorer:

1. Scan the QR code on the table. It's an address that ends in `/t/{code}`.
2. `GET /tables/{code}` says which table that is now, and who sits there.
3. `POST /tables/{code}/claim` with `{"entry": 12}`, the person's entry from `seats`. The answer has a `scorer_key`.
4. Send it as `X-Scorer-Key` with everything for this table.

## An example

```python
import json, urllib.request, uuid

SERVER, KEY = "https://app.mahyong.club", "mjn_…"

def ask(method, path, data=None):
    request = urllib.request.Request(f"{SERVER}/api/v1{path}", json.dumps(data).encode() if data else None, method=method,
                                     headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request) as answer:
        return json.load(answer)

me = ask("GET", "/me")
game = ask("POST", "/games", {"players": [f"@{me['username']}", "Joko", "Ani", "Dewi"], "ruleset": "zung-jung"})
seats = [p["id"] for p in sorted(game["players"], key=lambda p: p["seat"])]
hand = ask("POST", f"/games/{game['code']}/hands", {"id": str(uuid.uuid4()), "seats": seats, "winner": 0, "discarder": 1, "patterns": {"all-triplets": 1}})
print(hand["value"], hand["changes"], game["url"])
```
