"""What's on other servers: finding people and clubs there, and keeping what they share.

Something is only believed if it comes from the server that its id is on, or is signed by whoever it belongs to.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..accounts import clean_line, clean_text, instance_keys
from ..config import settings
from ..models import BlockedServer, Entry, Follow, Follower, RemoteActor, RemoteResult, SignUp, utcnow
from .. import urls
from . import ACCEPT, id_of, net
from .net import NetError, host_of
from .signatures import sign

KINDS = {"Group": "club", "Person": "person", "Service": "other", "Application": "other", "Organization": "other"}
FRESH = timedelta(minutes=5)                                         # for how long a key that doesn't fit isn't fetched again
MOST_PLACES, MOST_KEPT, LONGEST_OUTBOX = 100, 200, 50
MOST_POINTS = 1_000_000_000


# ---- which servers --------------------------------------------------------------------------------


def blocked(db: Session, host: str) -> bool:
    """Also if a domain that it's below is."""
    host = host.partition(":")[0].lower()
    parts = host.split(".")
    return db.scalar(select(BlockedServer.domain).where(BlockedServer.domain.in_([".".join(parts[n:]) for n in range(len(parts))]))) is not None


def is_here(address: str) -> bool:
    return host_of(address) == settings.domain


def domain_in(text: str) -> str:
    """Of an address that somebody typed: a domain, a page, or a person or club. "" if it can't be one."""
    text = text.strip().lower()
    host = host_of(text if "://" in text else f"https://{text.lstrip('@!').rpartition('@')[2]}")
    return host if settings.allow_private or "." in host and ":" not in host else ""


# ---- asking ---------------------------------------------------------------------------------------


def _object(answer: net.Answer) -> dict:
    try:
        found = json.loads(answer.body)
    except (ValueError, RecursionError):
        found = None
    if not isinstance(found, dict):
        raise NetError(f"{host_of(answer.url)} sent something that can't be read", final=True)
    return found


def fetch(db: Session, url: str) -> dict:
    """Something with an id on the server that it came from. Ends the transaction, so that nobody waits for the other server."""
    if not settings.federates:
        raise NetError("this server doesn't talk with others", final=True)
    host = host_of(url)
    if not host or is_here(url):
        raise NetError("it isn't on another server", final=True)
    if blocked(db, host):
        raise NetError(f"{host} is blocked here", final=True)
    private = instance_keys(db)[0]
    db.commit()
    url = url.partition("#")[0]
    answer = net.get(url, sign("GET", url, f"{urls.instance_actor()}#main-key", private) | {"Accept": ACCEPT})
    found = _object(answer)
    if host_of(id_of(found)) != host_of(answer.url):
        raise NetError("it belongs to another server", final=True)
    return found


def webfinger(db: Session, name: str, domain: str) -> str:
    """The id of name@domain."""
    if blocked(db, domain) or not settings.federates:
        raise NetError(f"{domain} is blocked here", final=True)
    db.commit()
    scheme = "http" if settings.allow_private else "https"
    answer = net.get(f"{scheme}://{domain}/.well-known/webfinger?{urlencode({'resource': f'acct:{name}@{domain}'})}", {"Accept": "application/jrd+json, application/json"})
    links = _object(answer).get("links")
    for link in links if isinstance(links, list) else []:
        if isinstance(link, dict) and link.get("rel") == "self" and "json" in str(link.get("type")) and id_of(link.get("href")):
            return link["href"]
    raise NetError(f"there's no {name} at {domain}", gone=True)


# ---- people and clubs -----------------------------------------------------------------------------


def _plain(text) -> str:
    """HTML from others as text."""
    text = re.sub(r"(?i)<br\s*/?>|</p>", "\n", text[:20_000] if isinstance(text, str) else "")
    return clean_text(html.unescape(re.sub(r"<[^>]*>", "", text)), 1000)


def line(text, most: int) -> str:
    return clean_line(html.unescape(text[:1000]), most) if isinstance(text, str) else ""


def _there(address, ap_id: str) -> str:
    """An address, if it's on the same server as what it belongs to."""
    address = id_of(address)
    return address if address and host_of(address) == host_of(ap_id) else ""


def store(db: Session, data: dict) -> RemoteActor:
    """A person or club that came from its own server."""
    ap_id, kind, key = id_of(data), KINDS.get(str(data.get("type"))), data.get("publicKey")
    inbox = _there(data.get("inbox"), ap_id)
    if not ap_id or is_here(ap_id) or not kind or not inbox:
        raise NetError("that's neither a person nor a club", final=True)
    ends = data.get("endpoints")
    actor = db.scalar(select(RemoteActor).where(RemoteActor.ap_id == ap_id))
    if actor is None:
        actor = RemoteActor(ap_id=ap_id)
        db.add(actor)
    actor.kind, actor.domain, actor.inbox = kind, host_of(ap_id), inbox
    actor.name = line(data.get("preferredUsername"), 64) or "?"
    actor.title, actor.about = line(data.get("name"), 80) or actor.name, _plain(data.get("summary"))
    actor.shared_inbox = _there(ends.get("sharedInbox"), ap_id) if isinstance(ends, dict) else ""
    actor.outbox, actor.url = _there(data.get("outbox"), ap_id), _there(data.get("url"), ap_id) or ap_id
    actor.public_key_pem = key["publicKeyPem"][:5000] if isinstance(key, dict) and isinstance(key.get("publicKeyPem"), str) and id_of(key.get("owner")) == ap_id else ""
    actor.shares = type(data.get("mahjongnet")) is int and kind != "other"
    actor.fetched_at = utcnow()
    db.flush()
    return actor


def known(db: Session, ap_id: str) -> RemoteActor | None:
    return db.scalar(select(RemoteActor).where(RemoteActor.ap_id == ap_id))


def key_of(db: Session, ap_id: str, key_id: str, again: bool) -> str | None:
    """The public key of whoever sent something, if `key_id` is theirs."""
    if host_of(key_id) != host_of(ap_id):
        return None
    actor = known(db, ap_id)
    if actor is None or again and utcnow() - actor.fetched_at > FRESH:
        actor = store(db, fetch(db, ap_id))
        db.commit()
        if actor.ap_id != ap_id:
            return None
    elif again:
        return None
    return actor.public_key_pem


def look(db: Session, actor: RemoteActor, just_fetched: bool = False) -> None:
    """How they are now, and what they shared lately."""
    if not just_fetched and store(db, fetch(db, actor.ap_id)).id != actor.id:
        raise NetError(f"{actor.ap_id} is somebody else now", final=True)
    if actor.shares and actor.outbox:
        items = fetch(db, actor.outbox).get("orderedItems")
        for item in items[:LONGEST_OUTBOX] if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("type") == "Create" and isinstance(item.get("object"), dict):
                keep(db, actor, item["object"])
    actor.looked_at = utcnow()
    db.commit()


ADDRESS = re.compile(r"[@!]?([A-Za-z0-9_.-]{1,64})@([A-Za-z0-9.-]{1,253}(?::[0-9]{1,5})?)")


def find(db: Session, text: str) -> RemoteActor:
    """By an address such as !club@example.com, or that of their page."""
    text = text.strip()
    if found := ADDRESS.fullmatch(text):
        text = webfinger(db, found[1].lower(), found[2].lower())
    actor = known(db, text)
    if actor is None or actor.looked_at is None or utcnow() - actor.looked_at > FRESH:
        actor = store(db, fetch(db, text))
        look(db, actor, just_fetched=True)
    return actor


def forget(db: Session, actors: list[int]) -> None:
    """They, and all that came from them. The caller commits."""
    for start in range(0, len(actors), 500):
        some = actors[start:start + 500]
        db.execute(update(Entry).where(Entry.actor_id.in_(some)).values(actor_id=None))                # their name stays, like a guest's
        for kind in (Follow, Follower, RemoteResult, SignUp):
            db.execute(delete(kind).where(kind.actor_id.in_(some)))
        db.execute(delete(RemoteActor).where(RemoteActor.id.in_(some)))


# ---- results --------------------------------------------------------------------------------------


def number(value, most: int = MOST_POINTS) -> int | float | None:
    return round(value, 2) if type(value) in (int, float) and abs(value) <= most else None           # NaN isn't


def _time(text) -> datetime | None:
    try:
        at = datetime.fromisoformat(text)
        return at.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0) if at.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def _read(result: dict) -> dict | None:
    """Only what's known, each in its range."""
    kind, places = result.get("kind"), []
    for place in result["places"][:MOST_PLACES] if isinstance(result.get("places"), list) else []:
        if isinstance(place, dict) and (rank := number(place.get("rank"), 10_000)) and (points := number(place.get("points"))) is not None:
            places.append({"rank": int(rank), "name": line(place.get("name"), 80), "points": points})
    if kind not in ("tournament", "game") or not places:
        return None
    own = result.get("own")
    own = {key: int(number(own.get(key), 10_000) or 0) for key in ("rank", "of")} if isinstance(own, dict) else None
    return {"kind": kind, "name": line(result.get("name"), 80), "ruleset": line(result.get("ruleset"), 30), "start": int(number(result.get("start")) or 0),
            "hands": int(number(result.get("hands"), 10_000) or 0), "places": places, "own": own}


def keep(db: Session, actor: RemoteActor, note: dict) -> None:
    """A result that they shared, or a new version of it. Anything else is left out."""
    ap_id, at, result = id_of(note), _time(note.get("published")), note.get("mahjongResult")
    if id_of(note.get("attributedTo")) != actor.ap_id or host_of(ap_id) != actor.domain or not ap_id or not isinstance(result, dict):
        return
    data = _read(result)
    if data is None or at is None or at > utcnow() + timedelta(days=1):
        return
    kept = db.scalar(select(RemoteResult).where(RemoteResult.ap_id == ap_id))
    if kept is None:
        kept = RemoteResult(ap_id=ap_id, actor_id=actor.id)
        db.add(kept)
    elif kept.actor_id != actor.id:
        return
    kept.at, kept.url, kept.data = at, _there(note.get("url"), ap_id) or ap_id, data
    db.flush()


def remove(db: Session, actor: RemoteActor, ap_id: str) -> None:
    db.execute(delete(RemoteResult).where(RemoteResult.ap_id == ap_id, RemoteResult.actor_id == actor.id))
