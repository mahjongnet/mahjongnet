"""People from here in tournaments on other servers. How the tournament goes is asked now and then, as it's kept there.

The other side, people from elsewhere in tournaments here, is in tournaments.py (sign_up_from) and ap/inbox.py.
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import push, ratelimit, urls
from .ap import id_of, net, outbound, remote
from .config import settings
from .errors import ServiceError
from .lang import day, later, tr
from .models import RemoteActor, SignUp, User, utcnow

log = logging.getLogger("uvicorn.error")
STATES = {"sent": later("Asked"), "player": later("Playing"), "substitute": later("Substitute"), "waiting": later("Waiting list"), "withdrawn": later("Withdrawn"),
          "refused": later("Not accepted"), "gone": later("Not on the list any more")}
COMING = ("sent", "player", "substitute", "waiting")
ON_THE_DAY, OTHERWISE, ON_SIGHT = timedelta(minutes=2), timedelta(hours=12), timedelta(seconds=30)      # how old what's shown can be
FORGOTTEN = 14                                                       # days after which one that was never finished isn't asked about any more
MOST_AT_ONCE = 20


@dataclass(frozen=True)
class Event:
    """A tournament elsewhere, as its server describes it."""
    ap_id: str
    club: str                                                        # its id
    name: str
    date: str
    time: str
    place: str
    ruleset: str
    open: bool                                                       # whether somebody from here can sign up now
    drawn: bool                                                      # from then on, only the organizers can take somebody off the list
    finished: bool
    of: int
    players: dict[str, dict] = field(default_factory=dict)           # those from other servers, by their ids


def _read(found: dict) -> Event:
    ap_id, club, about = id_of(found), id_of(found.get("attributedTo")), found.get("mahjongTournament")
    if found.get("type") != "Event" or not isinstance(about, dict) or not club or net.host_of(club) != net.host_of(ap_id):
        raise net.NetError("that isn't a tournament on a MahjongNet server", final=True)
    try:
        on = date.fromisoformat(str(about.get("date")))
    except ValueError:
        raise net.NetError("its date can't be read", final=True) from None
    time, place = str(about.get("time")), found.get("location")
    players = {}
    for one in about["players"][:1000] if isinstance(about.get("players"), list) else []:
        if isinstance(one, dict) and one.get("state") in ("player", "substitute", "waiting", "withdrawn") and (who := id_of(one.get("actor"))):
            players[who] = {"state": one["state"], **{key: int(n) if (n := remote.number(one.get(key), 10_000)) and n >= 1 else None for key in ("rank", "round", "table")}}
    return Event(ap_id, club, remote.line(found.get("name"), 100) or "?", on.isoformat(), time if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", time) else "",
                 remote.line(place.get("name"), 120) if isinstance(place, dict) else "", remote.line(about.get("ruleset"), 30), about.get("signup") is True, about.get("drawn") is True,
                 about.get("finished") is True, int(remote.number(about.get("of"), 10_000) or 0), players)


def look_up(db: Session, user: User, address: str) -> tuple[Event, RemoteActor]:
    """A tournament and its club, by the address of its page."""
    if not settings.federates:
        raise ServiceError(tr("This server doesn't connect with others."), 403)
    if wait := ratelimit.look_ups.wait(user.id):
        raise ServiceError(tr("Too many searches. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    ratelimit.look_ups.count(user.id)
    try:
        event = _read(remote.fetch(db, address.strip()[:1000]))
        club = remote.store(db, remote.fetch(db, event.club))
        if club.kind != "club" or club.ap_id != event.club:
            raise net.NetError("its club can't be found", final=True)
        db.commit()
    except net.NetError as e:
        db.rollback()
        raise ServiceError(tr("This tournament can't be found: {why}", why=str(e))) from None
    return event, club


def of(db: Session, user: User) -> Sequence[SignUp]:
    return db.scalars(select(SignUp).where(SignUp.user_id == user.id).order_by(SignUp.date.desc(), SignUp.id.desc()).limit(200)).all()


def coming(db: Session, user: User, most: int) -> Sequence[SignUp]:
    """What's next, for the front page."""
    return db.scalars(select(SignUp).where(SignUp.user_id == user.id, SignUp.state.in_(COMING), ~SignUp.finished, SignUp.date >= (date.today() - timedelta(days=1)).isoformat())
                      .order_by(SignUp.date, SignUp.time, SignUp.id).limit(most)).all()


def known(db: Session, user: User, ap_id: str) -> SignUp | None:
    return db.scalar(select(SignUp).where(SignUp.user_id == user.id, SignUp.ap_id == ap_id))


def _describe(row: SignUp, event: Event) -> None:
    row.name, row.date, row.time, row.place, row.of = event.name, event.date, event.time, event.place, event.of
    row.looked_at = utcnow()


def sign_up(db: Session, user: User, address: str) -> SignUp:
    event, club = look_up(db, user, address)
    row = known(db, user, event.ap_id)
    if row and row.state in COMING:
        return row
    if not event.open:
        raise ServiceError(tr("Sign-up for this tournament is closed. Ask the organizers."), 403)
    if row:
        db.delete(row)
        db.flush()
    row = SignUp(user_id=user.id, actor_id=club.id, ap_id=event.ap_id, code=secrets.token_urlsafe(16), state="sent")
    _describe(row, event)
    db.add(row)
    outbound.join(db, user, row, club)
    db.commit()
    outbound.wake()
    return row


def leave(db: Session, user: User, row: SignUp) -> None:
    """They can't come. Also takes one off their list that's over for them."""
    if row.state in COMING:
        try:
            event = _read(remote.fetch(db, row.ap_id))
        except net.NetError as e:
            db.rollback()
            raise ServiceError(tr("The other server can't be reached just now. Try again later, or tell the organizers.")) if not e.gone else ServiceError(tr("This tournament doesn't exist any more.")) from None
        if event.drawn and row.state != "sent":
            raise ServiceError(tr("The tables have been drawn already. Tell the organizers that you can't come."), 409)
        outbound.leave(db, user, row, row.actor)
    db.delete(row)
    db.commit()
    outbound.wake()


def refresh(db: Session, ap_id: str) -> None:
    """For everybody from here who's in it, and tells them what's new."""
    event, gone = None, False
    try:
        event = _read(remote.fetch(db, ap_id))
    except net.NetError as e:
        db.rollback()
        gone = e.gone
        log.info("Couldn't look at %s: %s", ap_id, e)
    news = []
    for row in db.scalars(select(SignUp).where(SignUp.ap_id == ap_id)).all():
        if event is None:
            row.looked_at = utcnow()
            if gone and row.state in COMING:
                row.state = "gone"
                news.append((row, "event", lambda: tr("This is cancelled.")))
            continue
        before = row.date, row.time, row.place
        mine = event.players.get(row.user.ap_id)
        _describe(row, event)
        was, row.finished = row.state, event.finished
        if mine:
            row.state, row.rank = mine["state"], mine["rank"] if event.finished else None
        elif was in COMING and was != "sent":
            row.state = "gone"
        if row.state in COMING and not event.finished and before != (row.date, row.time, row.place):
            row.reminded_at = None
            news.append((row, "event", lambda: " · ".join(filter(None, [tr("The time or the place has changed"), day(event.date), event.time, event.place]))))
        if (was, row.state) == ("waiting", "player"):
            news.append((row, "event", lambda: tr("You were on the waiting list, and now you have a place.")))
        seat = (mine["round"], mine["table"]) if mine and mine["table"] and not event.finished else (None, None)
        if seat != (row.round_number, row.table_number):
            row.round_number, row.table_number = seat
            if seat[1]:
                news.append((row, "table", lambda n=seat[1]: tr("You play at table {n}", n=n)))
    told = [(row.user_id, row.name, row.path, kind, say) for row, kind, say in news]
    db.commit()
    for who, name, path, kind, say in told:
        push.tell(db, [who], kind, lambda: (name, say()), path)


def answered(db: Session, row: SignUp, yes: bool, state: str) -> None:
    """By the other server. The caller commits."""
    if row.state in COMING:
        row.state = ("waiting" if state == "waiting" else "player") if yes else "refused"


def seen(db: Session, row: SignUp) -> None:
    """Somebody opens its page."""
    if not row.finished and row.state != "gone" and utcnow() - row.looked_at > ON_SIGHT:
        refresh(db, row.ap_id)


def refresh_all(db: Session) -> None:
    """Every minute: see chores.py. Around the day itself it's asked often, so that people hear about their table."""
    if not settings.federates:
        return
    today, now = date.today(), utcnow()
    due = {}
    for row in db.scalars(select(SignUp).where(~SignUp.finished, SignUp.state.in_(COMING), SignUp.date >= (today - timedelta(days=FORGOTTEN)).isoformat()).order_by(SignUp.looked_at)):
        near = abs((date.fromisoformat(row.date) - today).days) <= 1
        if now - row.looked_at > (ON_THE_DAY if near else OTHERWISE) - timedelta(seconds=10):
            due[row.ap_id] = None
    for ap_id in list(due)[:MOST_AT_ONCE]:
        refresh(db, ap_id)


def join_address(address: str) -> str:
    """Where somebody with such an account signs up: a page of their own server, which knows them. "" if it isn't an address."""
    name, _, domain = address.strip().lstrip("@").rpartition("@")
    domain = remote.domain_in(domain)
    return f"{'http' if settings.allow_private else 'https'}://{domain}/elsewhere" if domain and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name) else ""


def is_ours(ap_id: str) -> bool:
    return ap_id.startswith(f"{urls.base()}/")
