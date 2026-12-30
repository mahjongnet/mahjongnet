# How MahjongNet servers talk with each other

Servers use [ActivityPub](https://www.w3.org/TR/activitypub/), like Mastodon. People can follow players and clubs on other servers, and
see what they finished, and sign up for tournaments on other servers if the organizers allow it. Each server keeps its own games: others only get the result, with a link to the page that has everything.

## What an admin should know

- It works by itself once `base_url` is an `https://` address with a domain name. The address can't change after that.
- **Admin page → Other servers** shows which servers this one has to do with, and blocks them.
- There, admins can also choose servers for a **leaderboard together**. Each server only counts what was played on it, and the others add its
  totals to their own, every hour. A server believes these numbers, so only choose those that you trust. Both have to add each other to show
  the same. The other leaderboards never contain anything from elsewhere.
- **Site settings → Connect with other servers** turns it off, as does `federation = false` in `config.toml`.
- A web server in front has to pass on `/inbox`, `/ap/`, `/actor`, `/.well-known/webfinger` and `/.well-known/nodeinfo` too.
- What can't be delivered is tried again for a week, less and less often.
- To try out several servers on one computer, set `allow_private = true` on each. Never do that on a server that others can reach: it lets
  strangers make the server open addresses in its own network, and without HTTPS.

## What people should know

- Anyone can follow a club, also from Mastodon: search for its address, such as `!club@example.com` (on Mastodon `@club@example.com`).
- `followers` only says how many there are, never who. Players can hide the number: then it has no `totalItems`.
- Players can be followed unless they turn that off in their settings. Then their followers are removed, and their name is left out of
  the results that others get. This server asks the others to delete what they had, but can't make them.
- Whoever signs up for a tournament on another server is on its public list with their name and a link to their account. They start on the
  tournament's page there, and confirm on their own server. Nobody ever needs their password anywhere else.
- Only finished games are sent, two minutes after their end. Corrections and deletions are sent for 60 days.

## For developers

**Addresses.** People are `Person` at `/u/{name}`, and clubs are `Group` at `/c/{name}`. They share one set of names, and WebFinger finds
both. On servers that send results in the form below, they have `"mahjongnet": 1`.

**Signatures.** Everything sent to an inbox has an HTTP signature (draft-cavage-12, RSA-SHA256) that covers `(request-target)`, `host`,
`digest`, and `date` or `(created)`. Requests for objects are signed by the server's own `/actor`.

**Following.** `Follow`, answered with `Accept` or `Reject`, and ended with `Undo`, or with a later `Reject` when somebody removes a follower. Afterwards a server reads the `outbox` once for the
latest 20 results, and then once a day in case something was lost.

**Results.** A result is a `Note` with text for any software, and `mahjongResult` with the numbers. It comes in a `Create`, an `Update`
after a correction, or a `Delete`. Each player and club that shares a game has a `Note` of their own, and all have the same `url`.

```json
{
  "id": "https://example.com/ap/results/t12/u/budi", "type": "Note", "attributedTo": "https://example.com/u/budi",
  "url": "https://example.com/tournament/12", "published": "2026-12-29T12:00:00Z", "content": "…",
  "mahjongResult": {
    "kind": "tournament", "name": "Club Cup", "ruleset": "zung-jung", "start": 0, "hands": 32,
    "places": [{"rank": 1, "name": "Budi", "points": 34.5, "actor": "https://example.com/u/budi"}, {"rank": 2, "name": null, "points": 12}],
    "own": {"rank": 1, "of": 16}
  }
}
```

- `kind`: `tournament` or `game`. Casual games have no `name`.
- `start`: what everybody started with, which isn't in `points`. It's 25000 in Riichi, unless there were bonuses at the end.
- `places`: the best 100. `name` is `null` for people who don't want to be named. `actor` is there if they have an account.
- `own`: the place of the player whose `Note` it is.

**Tournaments.** A tournament is an `Event` at `/tournament/{number}`, whose `attributedTo` is the club. `mahjongTournament` has what's needed to
sign up from elsewhere:

```json
{
  "date": "2027-01-09", "time": "10:00", "ruleset": "zung-jung", "signup": true, "drawn": false, "finished": false, "of": 16,
  "players": [{"actor": "https://other.example/u/tuti", "state": "player", "round": 1, "table": 3}]
}
```

- `signup`: whether people from other servers can sign up now. `drawn`: from then on, nobody can cancel by themselves.
- `players`: only those from other servers. `state` is `player`, `substitute`, `waiting` or `withdrawn`. `round` and `table` are there while they
  play, and `rank` once it's over.
- `of`: how many play, or played.

The person sends a `Join` with the tournament's id as its `object` to the club's inbox. The club answers with `Accept`, in which `mahjongState` is `player` or
`waiting`, or with `Reject`. `Leave` cancels, and has no answer. After that, their server reads the `Event` again: every two minutes around the day
itself, and otherwise twice a day. To send somebody to their own server, link to `/elsewhere?url={the tournament's id}` there.

**Leaderboards.** `/ap/leaderboards` has the totals of everybody with an account who can be followed, and of people from elsewhere who played there:

```json
{"id": "https://example.com/ap/leaderboards", "type": "Object", "name": "MahjongNet", "mahjongLeaderboards": {
  "zung-jung": [{"actor": "https://example.com/u/budi", "name": "Budi", "tournament": {"points": 210, "played": 2, "hands": 64}, "casual": {"points": -40, "played": 1, "hands": 9}}]
}}
```

`hands` is how many hands the points are from, for the average of a hand. Without it, that person has no average.
In Riichi, `table` is the points without uma and oka, which the average is made from. Without it, there's no average either.

A server only believes what comes from the server that an `id` is on, or is signed by whoever it belongs to. It doesn't check whether
a result is true, so results from elsewhere only count in the
leaderboard together with servers that the admins chose.
