"""Addresses only other servers use. Those shared with people's browsers (/u/…, /c/…) are in web/routes.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import __version__, accounts, clubs, following, partners, ratelimit, urls, watching
from ..config import HOME, settings
from ..db import get_db
from ..models import Club, User
from ..web.deps import address
from . import CONTENT_TYPE, inbox, serialize
from .net import NetError

router = APIRouter()
LATEST = 20                                                          # results in an outbox
LONGEST = 1_000_000                                                  # bytes that are taken


def ap(obj: dict) -> JSONResponse:
    return JSONResponse(serialize.with_context(obj), media_type=CONTENT_TYPE, headers={"Vary": "Accept"})


@router.get("/.well-known/webfinger")
def webfinger(resource: str = "", db: Session = Depends(get_db)):
    name, domain = "", settings.domain
    if resource.startswith("acct:"):
        name, _, domain = resource[5:].lstrip("@!").rpartition("@")
    elif resource.startswith((urls.user(""), urls.club(""))):
        name = resource.rsplit("/", 1)[-1]
    name = name.lower()
    if domain.lower() != settings.domain or not name:
        raise HTTPException(404, "Not on this server")
    if name == "actor":
        ap_id = urls.instance_actor()
    else:
        found = accounts.find(db, name) or clubs.find(db, name)
        if found is None:
            raise HTTPException(404, "Nobody here by that name")
        ap_id = found.ap_id
    return JSONResponse({
        "subject": f"acct:{name}@{settings.domain}", "aliases": [ap_id],
        "links": [{"rel": "http://webfinger.net/rel/profile-page", "type": "text/html", "href": ap_id},
                  {"rel": "self", "type": CONTENT_TYPE, "href": ap_id}],
    }, media_type="application/jrd+json")


@router.get("/.well-known/nodeinfo")
def nodeinfo_links():
    return {"links": [{"rel": "http://nodeinfo.diaspora.software/ns/schema/2.1", "href": f"{urls.base()}/nodeinfo/2.1"}]}


@router.get("/nodeinfo/2.1")
def nodeinfo(db: Session = Depends(get_db)):
    users = db.scalar(select(func.count()).select_from(User).where(User.local))
    return {"version": "2.1", "software": {"name": "mahjongnet", "version": __version__, "repository": settings.source_url, "homepage": HOME}, "protocols": ["activitypub"],
            "services": {"inbound": [], "outbound": []}, "openRegistrations": settings.open_signups,
            "usage": {"users": {"total": users}}, "metadata": {"nodeName": settings.name}}


@router.get("/actor")
def server_actor(db: Session = Depends(get_db)):
    return ap(serialize.instance_actor(accounts.instance_keys(db)[1]))


@router.get("/ap/outbox")
def server_outbox():
    return ap(serialize.collection(f"{urls.base()}/ap/outbox", []))


@router.get("/ap/leaderboards")
def leaderboards(db: Session = Depends(get_db)):
    """For servers that have a leaderboard together with this one."""
    if not settings.federates:
        raise HTTPException(404, "This server doesn't connect with others")
    return ap(partners.totals(db))


def _followee(kind: str, name: str, db: Session = Depends(get_db)) -> User | Club:
    found = accounts.find(db, name) if kind == "u" else clubs.find(db, name) if kind == "c" else None
    if found is None:
        raise HTTPException(404, "There's nothing at this address")
    return found


def _shares(who: User | Club) -> bool:
    return isinstance(who, Club) or who.can_be_followed


@router.get("/ap/{kind}/{name}/outbox")
def outbox(who: User | Club = Depends(_followee), db: Session = Depends(get_db)):
    """The latest results. Other MahjongNet servers read them when somebody starts to follow."""
    found = watching.finished(db, who, most=LATEST) if _shares(who) else []
    return ap(serialize.collection(f"{urls.base()}/ap{who.path}/outbox", [serialize.created(serialize.result(thing, who, at)) for thing, at in found]))


@router.get("/ap/{kind}/{name}/followers")
def followers(who: User | Club = Depends(_followee), db: Session = Depends(get_db)):
    """Only how many, unless they hide that."""
    found = serialize.collection(serialize.followers(who), total=following.count(db, who))
    if isinstance(who, User) and who.hide_followers:
        del found["totalItems"]
    return ap(found)


@router.get("/ap/results/{key}/{kind}/{name}")
def result(key: str, who: User | Club = Depends(_followee), db: Session = Depends(get_db)):
    for thing, at in watching.finished(db, who) if _shares(who) else []:
        if serialize.key(thing) == key:
            return ap(serialize.result(thing, who, at))
    raise HTTPException(404, "There's nothing at this address")


async def _body(request: Request) -> bytes:
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > LONGEST:
            raise HTTPException(413, "That's too long")
    return body


@router.post("/inbox", status_code=202)
@router.post("/ap/{kind}/{name}/inbox", status_code=202)
def receive(request: Request, body: bytes = Depends(_body), db: Session = Depends(get_db)):
    if not settings.federates:
        raise HTTPException(403, "This server doesn't connect with others")
    if wait := ratelimit.inbox.wait(address(request)):
        raise HTTPException(429, "That's too much at once", {"Retry-After": str(wait)})
    ratelimit.inbox.count(address(request))
    target = request.scope.get("raw_path", request.url.path.encode()).decode("latin-1").partition("?")[0]
    for again in (True, True, False):                                # two messages may bring the same new person at once
        try:
            inbox.receive(db, target + (f"?{request.url.query}" if request.url.query else ""), request.headers, body)
            break
        except inbox.Refused as e:
            db.rollback()
            raise HTTPException(e.status, str(e)) from None
        except NetError as e:                                        # something in it can't be used
            db.rollback()
            raise HTTPException(400, str(e)) from None
        except IntegrityError:
            db.rollback()
            if not again:
                raise
    return Response(status_code=202)
