"""Private messages between people on this server. A message to everyone in a club is one to each of them: nobody sees who else got it,
and answers only go to whoever sent it.

Somebody who deletes a message deletes it for themselves: the other still has it. When both did, it's gone from the database, too.

They aren't encrypted, so whoever runs the server could read them in the database. The pages say so.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.orm import Session

from . import push, ratelimit
from .accounts import clean_line
from .errors import ServiceError
from .lang import tr
from .models import Block, Club, Message, User, utcnow

MOST = 4000                                                          # characters
PER_PAGE = 50
AGAIN = timedelta(seconds=30)                                        # the same text this soon is a button that was tapped twice


@dataclass(frozen=True)
class Conversation:
    """In the list. `last`: the latest message."""
    person: User
    last: Message
    unread: int


@dataclass(frozen=True)
class Thread:
    """What two people wrote to each other, the oldest first."""
    messages: Sequence[Message]
    more: bool                                                       # whether there are older ones
    clubs: dict[str, str]                                            # the titles of clubs that messages were sent to

    @property
    def stamp(self) -> str:
        """Another one after each message: see deps.unchanged."""
        return f"messages-{self.messages[-1].id if self.messages else 0}-{len(self.messages)}"


@dataclass(frozen=True)
class Sent:
    """A message to a whole club."""
    at: datetime
    sender: User
    text: str
    people: int


def _between(a: User, b: User):
    return ((Message.sender_id == a.id) & (Message.to_id == b.id)) | ((Message.sender_id == b.id) & (Message.to_id == a.id))


def _kept(user: User):
    """Those that somebody got or sent, and didn't delete."""
    return ((Message.to_id == user.id) & Message.to_deleted.is_(False)) | ((Message.sender_id == user.id) & Message.sender_deleted.is_(False))


def _text(text: str) -> str:
    text = "\n".join(clean_line(line, len(line)) for line in text.splitlines()).strip()
    if not text:
        raise ServiceError(tr("Write something first."))
    if len(text) > MOST:
        raise ServiceError(tr("That's too long. A message can have {n} characters.", n=MOST))
    return text


def _check(limiter: ratelimit.Limiter, key) -> None:
    if wait := limiter.wait(key):
        raise ServiceError(tr("That's many messages in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)


def unread(db: Session, user: User) -> int:
    return db.scalar(select(func.count()).select_from(Message).where(Message.to_id == user.id, Message.read_at.is_(None)))


def conversations(db: Session, user: User, page: int = 1) -> tuple[list[Conversation], bool]:
    """The latest first, and whether there are more. What they sent to a whole club isn't a conversation until somebody answers."""
    other = case((Message.sender_id == user.id, Message.to_id), else_=Message.sender_id).label("other")
    new = func.sum(case(((Message.to_id == user.id) & Message.read_at.is_(None), 1), else_=0))
    found = db.execute(select(other, func.max(Message.id), new).where(_kept(user), or_(Message.to_id == user.id, Message.club == ""))
                       .group_by(other).order_by(func.max(Message.id).desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    return [Conversation(db.get_one(User, who), db.get_one(Message, last), n) for who, last, n in found[:PER_PAGE]], len(found) > PER_PAGE


def thread(db: Session, user: User, person: User, page: int = 1) -> Thread:
    found = db.scalars(select(Message).where(_between(user, person), _kept(user)).order_by(Message.id.desc()).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1)).all()
    shown = found[:PER_PAGE][::-1]
    names = {m.club for m in shown if m.club}
    return Thread(shown, len(found) > PER_PAGE, dict(db.execute(select(Club.name, Club.title).where(Club.local, Club.name.in_(names))).all()) if names else {})


def mark_read(db: Session, user: User, person: User) -> None:
    db.execute(update(Message).where(Message.sender_id == person.id, Message.to_id == user.id, Message.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()


def send(db: Session, user: User, person: User, text: str) -> None:
    if user.id == person.id:
        raise ServiceError(tr("You can't write to yourself."))
    text = _text(text)
    if has_blocked(db, user, person):
        raise ServiceError(tr("You blocked {name}. Unblock them to write to them.", name=person.label), 403)
    if has_blocked(db, person, user):
        raise ServiceError(tr("{name} doesn't take messages from you.", name=person.label), 403)
    last = db.scalar(select(Message).where(_between(user, person)).order_by(Message.id.desc()).limit(1))
    if last and last.sender_id == user.id and last.text == text and last.at > utcnow() - AGAIN and not last.sender_deleted:
        return
    _check(ratelimit.messages, user.id)
    if last is None:
        _check(ratelimit.new_conversations, user.id)
        ratelimit.new_conversations.count(user.id)
    ratelimit.messages.count(user.id)
    db.add(Message(sender_id=user.id, to_id=person.id, text=text))
    db.commit()
    push.tell(db, [person.id], "message", lambda: (user.label, text), f"/messages/{user.username}")


def _delete(db: Session, user: User, person: User, which) -> int:
    between = _between(user, person) & which
    n = db.scalar(select(func.count()).select_from(Message).where(between, _kept(user)))
    db.execute(update(Message).where(between, Message.sender_id == user.id).values(sender_deleted=True))
    db.execute(update(Message).where(between, Message.to_id == user.id).values(to_deleted=True, read_at=func.coalesce(Message.read_at, utcnow())))
    # One to a whole club stays in the list of what was sent there.
    db.execute(delete(Message).where(between, Message.sender_deleted, Message.to_deleted, Message.club == ""))
    db.commit()
    return n


def delete_some(db: Session, user: User, person: User, numbers: Sequence[int]) -> int:
    """How many were deleted."""
    return _delete(db, user, person, Message.id.in_(numbers))


def delete_thread(db: Session, user: User, person: User, last: int) -> int:
    """All up to the last that they saw, so that one that came meanwhile isn't lost."""
    return _delete(db, user, person, Message.id <= last)


# ---- to everyone in a club ------------------------------------------------------------------------


def readers(db: Session, club: Club, sender: User) -> list[User]:
    """Everyone in the club, whatever they do there, but the sender and those who blocked them."""
    blocked = set(db.scalars(select(Block.user_id).where(Block.blocked_id == sender.id)))
    return [r.user for r in club.roles if r.user_id != sender.id and r.user_id not in blocked]


def send_to_club(db: Session, sender: User, club: Club, text: str) -> int:
    """How many people it was sent to."""
    text, people, now = _text(text), readers(db, club, sender), utcnow()
    if not people:
        raise ServiceError(tr("There's nobody else in the club yet."))
    last = next(iter(sent_to_club(db, club, 1)), None)
    if last and last.sender.id == sender.id and last.text == text and last.at > now - AGAIN:
        return last.people
    _check(ratelimit.club_messages, club.id)
    ratelimit.club_messages.count(club.id)
    db.add_all([Message(sender_id=sender.id, to_id=person.id, text=text, club=club.name, at=now) for person in people])
    db.commit()
    push.tell(db, [person.id for person in people], "message", lambda: (f"{sender.label} · {club.title}", text), f"/messages/{sender.username}")
    return len(people)


def sent_to_club(db: Session, club: Club, most: int = 20) -> list[Sent]:
    """The latest first."""
    found = db.execute(select(Message.at, Message.sender_id, Message.text, func.count()).where(Message.club == club.name)
                       .group_by(Message.at, Message.sender_id, Message.text).order_by(func.max(Message.id).desc()).limit(most)).all()
    return [Sent(at, db.get_one(User, sender), text, n) for at, sender, text, n in found]


# ---- blocking -------------------------------------------------------------------------------------


def has_blocked(db: Session, user: User, person: User) -> bool:
    return db.get(Block, (user.id, person.id)) is not None


def block(db: Session, user: User, person: User, on: bool) -> None:
    """They can't write to `user` any more. What they wrote before stays."""
    if user.id == person.id:
        raise ServiceError(tr("That can't be done."))
    known = db.get(Block, (user.id, person.id))
    if on and known is None:
        db.add(Block(user_id=user.id, blocked_id=person.id))
    elif known and not on:
        db.delete(known)
    db.commit()
