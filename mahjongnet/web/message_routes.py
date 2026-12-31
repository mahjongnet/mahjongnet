"""The pages of private messages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Query, Request
from sqlalchemy.orm import Session

from .. import accounts, messages
from ..db import get_db
from ..errors import ServiceError
from ..lang import many, tr
from ..models import Club, User
from .deps import FORM, flash, render, require_user, unchanged
from .routes import go, nothing, our_club

router = APIRouter()
PAGE = Query(1, ge=1, le=100_000)


def private(response):
    """Not kept by the browser, so that it can't be read there after logging out."""
    response.headers["Cache-Control"] = "no-store"
    return response


def _number(text: str) -> int:
    """0 if it isn't one that a message can have."""
    return int(text) if text.isascii() and text.isdigit() and len(text) < 19 else 0


def somebody(name: str, db: Session = Depends(get_db)) -> User:
    person = accounts.find(db, name)
    if person is None:
        raise nothing()
    return person


@router.get("/messages")
def inbox(request: Request, to: str = "", choose: bool = False, page: int = PAGE, user: User = Depends(require_user), db: Session = Depends(get_db)):
    error, status = None, 200
    if to.strip():
        if person := accounts.find(db, to):
            return go(f"/messages/{person.username}#write")
        error, status = tr("There's nobody called {name} on this server.", name=to.strip()[:80]), 404
    found, more = messages.conversations(db, user, page)
    return private(render(request, "messages.html", user, status=status, error=error, to=to[:80], found=found, more=more, page=page, choose=choose and bool(found)))


@router.post("/messages", dependencies=FORM)
def delete_threads(request: Request, chosen: list[str] = Form([], max_length=messages.PER_PAGE), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """`chosen`: usernames, each with the number of the last message that was shown."""
    n = 0
    for one in chosen:
        name, _, last = one.partition(":")
        if (person := accounts.find(db, name)) and (number := _number(last)):
            n += messages.delete_thread(db, user, person, number) > 0
    flash(request, many("{n} conversation deleted.", "{n} conversations deleted.", n) if n else tr("Nothing was chosen."))
    return go("/messages")


def _thread(request: Request, db: Session, user: User, person: User, page: int = 1, status: int = 200, **more):
    return private(render(request, "thread.html", user, status=status, person=person, thread=messages.thread(db, user, person, page), page=page,
                          blocked=messages.has_blocked(db, user, person), MOST=messages.MOST, **more))


@router.get("/messages/{name}")
def thread(request: Request, page: int = PAGE, choose: bool = False, person: User = Depends(somebody), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if person.id == user.id:
        return go("/messages")
    if page == 1 and not choose:
        if same := unchanged(request, messages.thread(db, user, person)):
            return same
        messages.mark_read(db, user, person)
    return _thread(request, db, user, person, page, choose=choose)


@router.post("/messages/{name}", dependencies=FORM)
def send(request: Request, text: str = Form(""), person: User = Depends(somebody), user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        messages.send(db, user, person, text)
    except ServiceError as e:
        if person.id == user.id:
            raise
        return _thread(request, db, user, person, status=e.status, error=e.message, text=text[:messages.MOST * 2])
    return go(f"/messages/{person.username}#write")


@router.post("/messages/{name}/delete", dependencies=FORM)
def delete(request: Request, chosen: list[str] = Form([], max_length=messages.PER_PAGE), last: str = Form(""), person: User = Depends(somebody),
           user: User = Depends(require_user), db: Session = Depends(get_db)):
    """`last`: the whole conversation, up to this message."""
    n = messages.delete_thread(db, user, person, _number(last)) if last else messages.delete_some(db, user, person, [_number(one) for one in chosen])
    flash(request, many("{n} message deleted.", "{n} messages deleted.", n) if n else tr("Nothing was chosen."))
    return go("/messages" if last else f"/messages/{person.username}")


@router.post("/messages/{name}/block", dependencies=FORM)
def block(request: Request, on: str = Form(""), person: User = Depends(somebody), user: User = Depends(require_user), db: Session = Depends(get_db)):
    messages.block(db, user, person, bool(on))
    flash(request, tr("{name} can't write to you any more.", name=person.label) if on else tr("{name} can write to you again.", name=person.label))
    return go(f"/messages/{person.username}")


def _club(request: Request, db: Session, user: User, club: Club, status: int = 200, **more):
    return private(render(request, "club_message.html", user, status=status, club=club, people=len(messages.readers(db, club, user)),
                          sent=messages.sent_to_club(db, club), MOST=messages.MOST, **more))


@router.get("/c/{name}/message")
def club_message(request: Request, club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _club(request, db, user, club)


@router.post("/c/{name}/message", dependencies=FORM)
def send_to_club(request: Request, text: str = Form(""), club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        n = messages.send_to_club(db, user, club, text)
    except ServiceError as e:
        return _club(request, db, user, club, e.status, error=e.message, text=text[:messages.MOST * 2])
    flash(request, many("Sent to {n} person.", "Sent to {n} people, each on their own.", n))
    return go(f"{club.path}/message")
