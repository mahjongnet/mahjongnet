"""Turning what this server holds into ActivityPub objects."""

from __future__ import annotations

from .. import urls
from ..links import linked
from ..models import Club, Tournament, User

CONTEXT = ["https://www.w3.org/ns/activitystreams", "https://w3id.org/security/v1"]


def with_context(obj: dict) -> dict:
    return {"@context": CONTEXT, **obj}


def _actor(ap_id: str, kind: str, name: str, inbox: str, public_key: str) -> dict:
    return {"id": ap_id, "type": kind, "preferredUsername": name, "inbox": inbox, "url": ap_id,
            "endpoints": {"sharedInbox": urls.shared_inbox()},
            "publicKey": {"id": f"{ap_id}#main-key", "owner": ap_id, "publicKeyPem": public_key}}


def user_actor(user: User) -> dict:
    return _actor(user.ap_id, "Person", user.username, user.inbox, user.public_key_pem) | {
        "name": user.label, "outbox": f"{urls.base()}/ap/u/{user.username}/outbox", "published": f"{user.created_at:%Y-%m-%dT%H:%M:%SZ}",
        **({"summary": _html(user.about)} if user.about else {}),
        **({"attachment": [{"type": "PropertyValue", "name": "Link", "value": _html(user.link)}]} if user.link else {}),
        **({"icon": {"type": "Image", "mediaType": "image/png", "url": f"{urls.base()}{user.avatar_path}"}} if user.avatar else {})}


def _html(text: str) -> str:
    return str(linked(text)).replace("\n", "<br>")


def club_actor(club: Club) -> dict:
    there = f"{urls.base()}/ap/c/{club.name}"
    return _actor(club.ap_id, "Group", club.name, club.inbox, club.public_key_pem) | {
        "name": club.title, "summary": _html(club.description), "outbox": f"{there}/outbox",
        "followers": f"{there}/followers", "published": f"{club.created_at:%Y-%m-%dT%H:%M:%SZ}",
        **({"icon": {"type": "Image", "mediaType": "image/png", "url": f"{urls.base()}{club.logo_path}"}} if club.logo else {})}


def instance_actor(public_key: str) -> dict:
    return _actor(urls.instance_actor(), "Application", "actor", urls.shared_inbox(), public_key) | {
        "url": urls.base(), "outbox": f"{urls.base()}/ap/outbox"}


def tournament(t: Tournament) -> dict:
    """Players aren't in it: whether their results are shared with other servers is up to them."""
    return {"id": t.ap_id, "type": "Event", "name": t.name, "url": t.ap_id, "attributedTo": t.club.ap_id, "audience": t.club.ap_id,
            "startTime": f"{t.date}T00:00:00Z", "published": f"{t.created_at:%Y-%m-%dT%H:%M:%SZ}",
            **({"summary": _html(t.about)} if t.about else {}),
            **({"location": {"type": "Place", "name": t.place}} if t.place else {})}


def empty(address: str) -> dict:
    return {"id": address, "type": "OrderedCollection", "totalItems": 0, "orderedItems": []}
