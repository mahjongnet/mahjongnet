"""Addresses only other servers use. Those shared with people's browsers (/u/…, /c/…) are in web/routes.py."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import __version__, accounts, clubs, urls
from ..config import HOME, settings
from ..db import get_db
from ..models import User
from . import CONTENT_TYPE, serialize

router = APIRouter()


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
    return ap(serialize.empty(f"{urls.base()}/ap/outbox"))


@router.get("/ap/u/{name}/outbox")
def user_outbox(name: str, db: Session = Depends(get_db)):
    if accounts.find(db, name) is None:
        raise HTTPException(404, "Nobody here by that name")
    return ap(serialize.empty(f"{urls.base()}/ap/u/{name}/outbox"))


@router.get("/ap/c/{name}/{what}")
def club_collection(name: str, what: str, db: Session = Depends(get_db)):
    if what not in ("outbox", "followers") or clubs.find(db, name) is None:
        raise HTTPException(404, "There's nothing at this address")
    return ap(serialize.empty(f"{urls.base()}/ap/c/{name}/{what}"))


@router.post("/inbox")
@router.post("/ap/u/{name}/inbox")
@router.post("/ap/c/{name}/inbox")
def inbox():
    """Said plainly, so that nobody's server believes that a follow has arrived."""
    raise HTTPException(501, "This server can't take messages yet")
