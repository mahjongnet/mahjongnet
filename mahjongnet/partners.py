"""A leaderboard together with other servers, which the admins choose. Each server only counts what was played on it, and tells the others the totals.

This server believes what those others say. That's why nobody is asked by itself, and why the other leaderboards here don't count it.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import admin, rankings, tournaments, urls
from .ap import id_of, net, remote
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import Partner, User, utcnow

log = logging.getLogger("uvicorn.error")
AGAIN = timedelta(hours=1)
MOST, MOST_PEOPLE = 50, 1000                                         # servers, and people of each ruleset
KINDS = ("tournament", "casual")


def _address(domain: str) -> str:
    return f"{'http' if settings.allow_private else 'https'}://{domain}/ap/leaderboards"


def totals(db: Session) -> dict:
    """What this server tells others: only people with an account who can be followed, here or elsewhere."""
    found = {}
    for ruleset in rankings.board(db).rulesets:
        people = []
        for line in sorted(rankings.lines(db, ruleset=ruleset)[2], key=lambda line: -line.played("total")):
            if address := _id(line):
                people.append({"actor": address, "name": line.name} | {kind: _counts(line, kind, ruleset) for kind in KINDS if getattr(line, kind) is not None})
        if people:
            found[ruleset] = people[:MOST_PEOPLE]
    return {"id": f"{urls.base()}/ap/leaderboards", "type": "Object", "name": settings.name, "mahjongLeaderboards": found}


def _counts(line: rankings.Line, kind: str, ruleset: str) -> dict:
    found = {"points": getattr(line, kind), "played": line.played(kind)}
    if hands := line.hands(kind):
        found["hands"] = hands
    if ruleset == "riichi":
        found["table"] = line.table(kind)
    return found


def _id(line: rankings.Line) -> str:
    return line.actor.ap_id if line.actor else line.user.ap_id if line.user and line.user.can_be_followed else ""


def every(db: Session) -> Sequence[Partner]:
    return db.scalars(select(Partner).order_by(Partner.domain)).all()


def add(db: Session, by: User, text: str) -> Partner:
    domain = remote.domain_in(text)
    if not domain:
        raise ServiceError(tr("Write the server's address, such as mahjong.example.com."))
    if domain == settings.domain:
        raise ServiceError(tr("That's this server."))
    if remote.blocked(db, domain):
        raise ServiceError(tr("This server is blocked here."))
    partner = db.get(Partner, domain)
    if partner is None:
        if len(every(db)) >= MOST:
            raise ServiceError(tr("That's too many servers."))
        partner = Partner(domain=domain)
        db.add(partner)
        admin.note(db, by, "partner", domain)
        db.commit()
    refresh(db, partner)
    return partner


def remove(db: Session, by: User, domain: str) -> None:
    if partner := db.get(Partner, domain):
        db.delete(partner)
        admin.note(db, by, "no-partner", domain)
        db.commit()


def _read(found: dict) -> dict:
    """Only what's known, each in its range."""
    sent, data = found.get("mahjongLeaderboards"), {}
    if not isinstance(sent, dict):
        raise net.NetError("it doesn't share a leaderboard", final=True)
    for ruleset in tournaments.RULESETS:
        people = {}
        for one in sent[ruleset][:MOST_PEOPLE] if isinstance(sent.get(ruleset), list) else []:
            if not isinstance(one, dict) or not net.host_of(address := id_of(one.get("actor"))):
                continue
            counts = {}
            for kind in KINDS:
                part = one.get(kind)
                if isinstance(part, dict) and (points := remote.number(part.get("points"))) is not None and (played := remote.number(part.get("played"), 100_000)) and played >= 1:
                    table = remote.number(part.get("table")) if ruleset == "riichi" else points
                    counts[kind] = [round(points), int(played), int(remote.number(part.get("hands"), 1_000_000) or 0), None if table is None else round(table)]                                     # an older server doesn't tell the hands, or the points without uma and oka
            if counts:
                people[address] = {"name": remote.line(one.get("name"), 80) or "?", **counts}
        if people:
            data[ruleset] = people
    return data


def refresh(db: Session, partner: Partner) -> None:
    domain = partner.domain
    try:
        found, error = remote.fetch(db, _address(domain)), ""
        title, data = remote.line(found.get("name"), 80), _read(found)
    except net.NetError as e:
        db.rollback()
        error = str(e)
        log.info("Couldn't get the leaderboards of %s: %s", domain, e)
    partner = db.get(Partner, domain)
    if partner is None:                                              # it was taken off the list meanwhile
        return
    partner.asked_at, partner.error = utcnow(), error[:300]
    if not error:
        partner.title, partner.data, partner.fetched_at = title, data, partner.asked_at
    db.commit()


def refresh_all(db: Session) -> None:
    """Now and then: see chores.py."""
    if settings.federates:
        for domain in db.scalars(select(Partner.domain).where(Partner.asked_at.is_(None) | (Partner.asked_at < utcnow() - AGAIN + timedelta(minutes=1)))).all():
            if partner := db.get(Partner, domain):
                refresh(db, partner)


def board(db: Session, ruleset: str = "", by: str = "total", up: bool = False, page: int = 1, average: bool | None = None) -> rankings.Board:
    """Everybody's points on all these servers together."""
    partners = [p for p in every(db) if p.data]
    own = rankings.board(db)
    rulesets = [key for key in tournaments.RULESETS if key in own.rulesets or any(key in p.data for p in partners)]
    if ruleset not in tournaments.RULESETS:
        ruleset = own.ruleset if own.ruleset in rulesets or not rulesets else rulesets[0]
    found = {address: line for line in rankings.lines(db, ruleset=ruleset)[2] if (address := _id(line))}
    here = {user.ap_id: user for user in db.scalars(select(User).where(User.local))}
    for partner in partners:
        for address, one in partner.data.get(ruleset, {}).items():
            user = here.get(address)
            if net.host_of(address) == settings.domain and not (user and user.can_be_followed):
                continue                                             # they left, or don't want to be shown any more
            line = found.get(address)
            if line is None:
                line = found[address] = rankings.Line(user, user.label if user else one["name"], None, address="" if user else address)
            elif not user and net.host_of(address) == partner.domain:
                line.name = one["name"]                              # their own server knows best
            for kind, count in (("tournament", "tournaments"), ("casual", "games")):
                if kind in one:
                    setattr(line, kind, (getattr(line, kind) or 0) + one[kind][0])
                    setattr(line, count, getattr(line, count) + one[kind][1])
                    before, hands = line.hands(kind), one[kind][2] if len(one[kind]) > 2 else 0
                    setattr(line, f"{kind}_hands", before + hands if hands > 0 and before is not None else None)
                    before, table = line.table(kind), one[kind][3] if len(one[kind]) > 3 else None if ruleset == "riichi" else one[kind][0]
                    setattr(line, f"{kind}_table", None if before is None or table is None else before + table)
    return rankings.ordered(ruleset, rulesets, list(found.values()), by, up, page, average=average)
