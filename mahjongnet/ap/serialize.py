"""Turning what this server holds into ActivityPub objects."""

from __future__ import annotations

import html
from datetime import datetime

from .. import casual, lang, tournaments, urls
from ..config import HOME
from ..lang import tr
from ..links import linked
from ..models import CasualGame, Club, RemoteActor, Tournament, User
from ..scoring import riichi
from ..web.deps import grouped, signed
from . import PUBLIC

VERSION = 1                                                          # of what docs/federation.md describes
MOST_PLACES = 100
CONTEXT = ["https://www.w3.org/ns/activitystreams", "https://w3id.org/security/v1",
           {"mn": f"{HOME}/blob/main/docs/federation.md#", "mahjongnet": "mn:mahjongnet", "mahjongResult": {"@id": "mn:mahjongResult", "@type": "@json"},
            "mahjongLeaderboards": {"@id": "mn:mahjongLeaderboards", "@type": "@json"}, "mahjongTournament": {"@id": "mn:mahjongTournament", "@type": "@json"}}]


def time(at: datetime) -> str:
    return f"{at:%Y-%m-%dT%H:%M:%SZ}"


def with_context(obj: dict) -> dict:
    return {"@context": CONTEXT, **obj}


def _actor(ap_id: str, kind: str, name: str, inbox: str, public_key: str) -> dict:
    return {"id": ap_id, "type": kind, "preferredUsername": name, "inbox": inbox, "url": ap_id,
            "endpoints": {"sharedInbox": urls.shared_inbox()},
            "publicKey": {"id": f"{ap_id}#main-key", "owner": ap_id, "publicKeyPem": public_key}}


def user_actor(user: User) -> dict:
    return _actor(user.ap_id, "Person", user.username, user.inbox, user.public_key_pem) | {
        "name": user.label, "mahjongnet": VERSION, "outbox": f"{urls.base()}/ap/u/{user.username}/outbox", "followers": followers(user), "published": f"{user.created_at:%Y-%m-%dT%H:%M:%SZ}",
        **({"summary": _html(user.about)} if user.about else {}),
        **({"attachment": [{"type": "PropertyValue", "name": "Link", "value": _html(user.link)}]} if user.link else {}),
        **({"icon": {"type": "Image", "mediaType": "image/png", "url": f"{urls.base()}{user.avatar_path}"}} if user.avatar else {})}


def _html(text: str) -> str:
    return str(linked(text)).replace("\n", "<br>")


def club_actor(club: Club) -> dict:
    there = f"{urls.base()}/ap/c/{club.name}"
    return _actor(club.ap_id, "Group", club.name, club.inbox, club.public_key_pem) | {
        "name": club.title, "mahjongnet": VERSION, "summary": _html(club.description), "outbox": f"{there}/outbox",
        "followers": f"{there}/followers", "published": f"{club.created_at:%Y-%m-%dT%H:%M:%SZ}",
        **({"icon": {"type": "Image", "mediaType": "image/png", "url": f"{urls.base()}{club.logo_path}"}} if club.logo else {})}


def actor(who: User | Club) -> dict:
    return user_actor(who) if isinstance(who, User) else club_actor(who)


def followers(who: User | Club) -> str:
    return f"{urls.base()}/ap{who.path}/followers"


def instance_actor(public_key: str) -> dict:
    return _actor(urls.instance_actor(), "Application", "actor", urls.shared_inbox(), public_key) | {
        "url": urls.base(), "outbox": f"{urls.base()}/ap/outbox"}


def tournament(t: Tournament) -> dict:
    """Of the players, only those from other servers are in it, for their servers. The others are in the result once it's over, if they allow that."""
    now, places = {}, {s.player.id: s.rank for s in tournaments.leaderboard(t)} if t.finished_at else {}
    if r := t.open_round:
        now = {seat.entry_id: {"round": r.number, "table": seat.table} for seat in r.seats if seat.table}
    players = [{"actor": e.actor.ap_id, "state": e.kind, **now.get(e.id, {}), **({"rank": places[e.id]} if e.id in places else {})} for e in t.entries if e.actor]
    return {"id": t.ap_id, "type": "Event", "name": t.name, "url": t.ap_id, "attributedTo": t.club.ap_id, "audience": t.club.ap_id,
            "startTime": f"{t.date}T00:00:00Z", "published": f"{t.created_at:%Y-%m-%dT%H:%M:%SZ}",
            "mahjongTournament": {"date": t.date, "time": t.time, "ruleset": t.ruleset, "signup": t.elsewhere == "yes" and tournaments.signup_open(t), "drawn": bool(t.rounds),
                                  "finished": t.finished_at is not None, "of": len(places) or sum(e.kind == "player" for e in t.entries), "players": players},
            **({"summary": _html(t.about)} if t.about else {}),
            **({"location": {"type": "Place", "name": t.place, **({"latitude": t.venue.lat, "longitude": t.venue.lon} if t.venue and t.venue.lat is not None else {})}} if t.place else {})}


# ---- results --------------------------------------------------------------------------------------


def key(thing: Tournament | CasualGame) -> str:
    return f"t{thing.id}" if isinstance(thing, Tournament) else f"g{thing.code}"


def result_id(which: str, who: User | Club) -> str:
    return urls.result(which, who.path.lstrip("/"))


def _place(rank: int, name: str, user: User | RemoteActor | None, points: float) -> dict:
    """People with an account who don't want to be followed stay unnamed. Guests are only a name that somebody wrote."""
    if isinstance(user, User) and not user.can_be_followed:
        return {"rank": rank, "name": None, "points": points}
    return {"rank": rank, "name": name, "points": points, **({"actor": user.ap_id} if user else {})}


def _html_of(found: dict, title: str) -> str:
    """For other software, which only shows this."""
    points = (lambda n: grouped(found["start"] + n)) if found["start"] else signed
    lines = [f"{p['rank']}. {p['name'] or tr('Somebody')}{f': {points(p["points"])}' if found['kind'] == 'game' else ''}" for p in found["places"][:8]]
    own = [tr("Place {n} of {all}", n=found["own"]["rank"], all=found["own"]["of"])] if found.get("own") else []
    return "".join(f"<p>{part}</p>" for part in (f"<strong>{html.escape(title)}</strong>", *own, "<br>".join(html.escape(line) for line in lines)))


def result(thing: Tournament | CasualGame, who: User | Club, at: datetime) -> dict:
    """A game that's over, as a post that any software in the fediverse can show, with the numbers for other MahjongNet servers."""
    if isinstance(thing, Tournament):
        board = tournaments.leaderboard(thing)
        places = [_place(s.rank, s.player.name, s.player.user or s.player.actor, s.points) for s in board]
        mine = next((s.rank for s in board if s.player.user_id == who.id), None)
        found = {"kind": "tournament", "name": thing.name, "ruleset": thing.ruleset, "start": 0, "hands": thing.hands * len(thing.started)}
    else:
        totals = casual.totals(thing)
        places = [_place(s.rank, s.player.label, s.player.user, s.points) for s in totals]
        mine = next((s.rank for s in totals if s.player.user_id == who.id), None)
        start = riichi.START_POINTS if thing.ruleset == "riichi" and not any(casual.end_bonus(thing).values()) else 0
        found = {"kind": "game", "name": "", "ruleset": thing.ruleset, "start": start, "hands": len(thing.hands)}
    found |= {"places": places[:MOST_PLACES]} | ({"own": {"rank": mine, "of": len(places)}} if isinstance(who, User) and mine else {})
    texts, address = {}, thing.ap_id if isinstance(thing, Tournament) else urls.casual(thing.code)
    for code in lang.catalogs():
        with lang.using(code):
            title = f"{found['name'] or tr('Casual play')} · {tr(tournaments.RULESETS[thing.ruleset])}"
            texts[code] = _html_of(found, title) + f'<p><a href="{address}">{address}</a></p>'
    return {"id": result_id(key(thing), who), "type": "Note", "attributedTo": who.ap_id, "to": [PUBLIC], "cc": [followers(who)], "published": time(at), "url": address,
            "content": texts["en"], "contentMap": texts, "mahjongResult": found}


def created(note: dict) -> dict:
    return {"id": f"{note['id']}#create", "type": "Create", "actor": note["attributedTo"], "to": note["to"], "cc": note["cc"], "published": note["published"], "object": note}


def collection(address: str, items: list[dict] | None = None, total: int | None = None) -> dict:
    return {"id": address, "type": "OrderedCollection", "totalItems": len(items or []) if total is None else total, **({} if items is None else {"orderedItems": items})}
