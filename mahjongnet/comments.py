"""What people say under a tournament, a casual game or a game night, and the little pictures they react with. Everyone can read it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import casual, clubs, messages, push, ratelimit
from .accounts import clean_line
from .errors import ServiceError
from .lang import later, tr
from .models import Block, CasualGame, Club, Comment, GameNight, Reaction, Tournament, User, utcnow

Thing = Tournament | CasualGame | GameNight
REACTIONS = {"like": ("👍", later("Like")), "bravo": ("👏", later("Bravo")), "fire": ("🔥", later("On fire")), "laugh": ("😂", later("Funny")), "wow": ("😮", later("Wow"))}
LONGEST, MOST, SHOWN = 1000, 1000, 50


@dataclass(frozen=True)
class Talk:
    """For the page. `address`: where its forms go."""
    address: str
    comments: Sequence[Comment]
    older: int                                                       # how many aren't shown
    counts: dict[str, int]                                           # of each reaction
    mine: frozenset[str]
    can_delete: bool                                                 # what others wrote


def _column(kind: type[Comment] | type[Reaction], thing: Thing):
    return kind.tournament_id if isinstance(thing, Tournament) else kind.game_id if isinstance(thing, CasualGame) else kind.night_id


def _address(thing: Thing) -> str:
    return f"/talk/tournament/{thing.id}" if isinstance(thing, Tournament) else f"/talk/play/{thing.code}" if isinstance(thing, CasualGame) else f"/talk/event/{thing.id}"


def find(db: Session, kind: str, key: str) -> Thing | None:
    if kind == "play":
        return casual.find(db, key)
    table = {"tournament": Tournament, "event": GameNight}.get(kind)
    return db.get(table, int(key)) if table and key.isascii() and key.isdigit() and len(key) < 16 else None


def _club(thing: Thing) -> Club | None:
    return thing.club


def is_on(thing: Thing) -> bool:
    club = _club(thing)
    return club is None or club.talk


def runs(thing: Thing, user: User | None) -> bool:
    """Whether they can delete what others wrote."""
    if user is None:
        return False
    club = _club(thing)
    return bool(user.powers) or club is not None and clubs.role(club, user) == "organizer" or isinstance(thing, CasualGame) and thing.owner_id == user.id


def of(db: Session, thing: Thing, user: User | None, everything: bool = False) -> Talk | None:
    """The oldest first. Without what was written by people that they blocked. None if the club doesn't want any."""
    if not is_on(thing):
        return None
    here = _column(Comment, thing) == thing.id
    if user:
        here &= Comment.user_id.not_in(select(Block.blocked_id).where(Block.user_id == user.id))
    all_ = db.scalar(select(func.count()).select_from(Comment).where(here)) or 0
    query = select(Comment).where(here).order_by(Comment.id.desc())
    found = db.scalars(query if everything else query.limit(SHOWN)).all()[::-1]
    reactions = db.execute(select(Reaction.user_id, Reaction.kind).where(_column(Reaction, thing) == thing.id)).all()
    counts = Counter(kind for _, kind in reactions)
    return Talk(_address(thing), found, all_ - len(found), {key: counts[key] for key in REACTIONS}, frozenset(kind for who, kind in reactions if user and who == user.id), runs(thing, user))


def _check(db: Session, thing: Thing, user: User) -> None:
    if not is_on(thing):
        raise ServiceError(tr("This club has turned comments off."), 403)
    host = thing.owner if isinstance(thing, CasualGame) else db.get(User, thing.created_by_id) if thing.created_by_id else None
    if host and messages.has_blocked(db, host, user):
        raise ServiceError(tr("You can't comment here."), 403)


def add(db: Session, thing: Thing, user: User, text: str) -> Comment | None:
    """None if it's the same as their last one, sent a moment ago: a button that was tapped twice."""
    _check(db, thing, user)
    text = "\n".join(clean_line(line, len(line)) for line in text.splitlines()).strip()
    if not text:
        raise ServiceError(tr("Write something first."))
    if len(text) > LONGEST:
        raise ServiceError(tr("That's too long. A comment can have {n} characters.", n=LONGEST))
    here = _column(Comment, thing)
    last = db.scalar(select(Comment).where(here == thing.id).order_by(Comment.id.desc()).limit(1))
    if last and last.user_id == user.id and last.text == text and last.at > utcnow() - messages.AGAIN:
        return None
    if (db.scalar(select(func.count()).select_from(Comment).where(here == thing.id)) or 0) >= MOST:
        raise ServiceError(tr("There are too many comments here already."))
    if wait := ratelimit.comments.wait(user.id):
        raise ServiceError(tr("That's many comments in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    ratelimit.comments.count(user.id)
    comment = Comment(user_id=user.id, text=text, **{here.key: thing.id})
    db.add(comment)
    db.commit()
    push.tell(db, _concerned(db, thing, user), "comment", lambda: (f"{user.label} · {_name(thing)}", text), f"{thing.path}#talk", but=user.id)
    return comment


def _name(thing: Thing) -> str:
    return thing.name if isinstance(thing, Tournament) else thing.title if isinstance(thing, GameNight) else tr("Casual game")


def _concerned(db: Session, thing: Thing, writer: User) -> set[int]:
    """Whoever organizes it, plays in it if it's a casual game, or wrote something there, but not those who blocked the writer."""
    people = {thing.owner_id, *(p.user_id for p in thing.players)} if isinstance(thing, CasualGame) else {thing.created_by_id}
    people |= set(db.scalars(select(Comment.user_id).where(_column(Comment, thing) == thing.id)))
    return people - {None} - set(db.scalars(select(Block.user_id).where(Block.blocked_id == writer.id)))


def delete(db: Session, thing: Thing, user: User, number: int) -> None:
    comment = db.get(Comment, number)
    if comment is None or getattr(comment, _column(Comment, thing).key) != thing.id:
        return                                                       # somebody else was faster
    if comment.user_id != user.id and not runs(thing, user):
        raise ServiceError(tr("Only whoever wrote it, and the organizers, can delete a comment."), 403)
    db.delete(comment)
    db.commit()


def react(db: Session, thing: Thing, user: User, kind: str) -> None:
    """The second time takes it back."""
    _check(db, thing, user)
    if kind not in REACTIONS:
        raise ServiceError(tr("That can't be done."))
    column = _column(Reaction, thing)
    known = db.scalar(select(Reaction).where(column == thing.id, Reaction.user_id == user.id, Reaction.kind == kind))
    if known:
        db.delete(known)
    else:
        db.add(Reaction(user_id=user.id, kind=kind, **{column.key: thing.id}))
    db.commit()
