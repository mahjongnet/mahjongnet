# How MahjongNet servers talk with each other

Servers use [ActivityPub](https://www.w3.org/TR/activitypub/), like Mastodon. People can follow players and clubs on other servers, and
see what they finished. Each server keeps its own games: others only get the result, with a link to the page that has everything.

## What an admin should know

- It works by itself once `base_url` is an `https://` address with a domain name. The address can't change after that.
- **Admin page → Other servers** shows which servers this one has to do with, and blocks them.
- **Site settings → Connect with other servers** turns it off, as does `federation = false` in `config.toml`.
- A web server in front has to pass on `/inbox`, `/ap/`, `/actor`, `/.well-known/webfinger` and `/.well-known/nodeinfo` too.
- What can't be delivered is tried again for a week, less and less often.
- To try out several servers on one computer, set `allow_private = true` on each. Never do that on a server that others can reach: it lets
  strangers make the server open addresses in its own network, and without HTTPS.

## What people should know

- Anyone can follow a club, also from Mastodon: search for its address, such as `!club@example.com` (on Mastodon `@club@example.com`).
- Players can be followed unless they turn that off in their settings. Then their followers are removed, and their name is left out of
  the results that others get. This server asks the others to delete what they had, but can't make them.
- Only finished games are sent, two minutes after their end. Corrections and deletions are sent for 60 days.

## For developers

**Addresses.** People are `Person` at `/u/{name}`, and clubs are `Group` at `/c/{name}`. They share one set of names, and WebFinger finds
both. On servers that send results in the form below, they have `"mahjongnet": 1`.

**Signatures.** Everything sent to an inbox has an HTTP signature (draft-cavage-12, RSA-SHA256) that covers `(request-target)`, `host`,
`digest`, and `date` or `(created)`. Requests for objects are signed by the server's own `/actor`.

**Following.** `Follow`, answered with `Accept` or `Reject`, and ended with `Undo`. Afterwards a server reads the `outbox` once for the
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

A server only believes what comes from the server that an `id` is on, or is signed by whoever it belongs to. It doesn't check whether
a result is true, so results from elsewhere don't count in leaderboards here.
