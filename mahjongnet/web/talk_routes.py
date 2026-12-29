"""Comments and reactions. They're shown on the pages of what they're about."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import comments
from ..db import get_db
from ..models import User
from .deps import FORM, current_user, render, require_user
from .routes import go, nothing

router = APIRouter(prefix="/talk/{kind}/{key}")


def a_thing(kind: str, key: str, db: Session = Depends(get_db)) -> comments.Thing:
    thing = comments.find(db, kind, key)
    if thing is None:
        raise nothing()
    return thing


@router.get("")
def all_comments(request: Request, thing: comments.Thing = Depends(a_thing), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    talk = comments.of(db, thing, user, everything=True)
    if talk is None:
        raise nothing()
    return render(request, "talk.html", user, thing=thing, talk=talk)


@router.post("", dependencies=FORM)
def comment(text: str = Form(""), thing: comments.Thing = Depends(a_thing), user: User = Depends(require_user), db: Session = Depends(get_db)):
    comments.add(db, thing, user, text)
    return go(f"{thing.path}#talk")


@router.post("/react", dependencies=FORM)
def react(reaction: str = Form(""), thing: comments.Thing = Depends(a_thing), user: User = Depends(require_user), db: Session = Depends(get_db)):
    comments.react(db, thing, user, reaction)
    return go(f"{thing.path}#talk")


@router.post("/delete", dependencies=FORM)
def delete(comment: int = Form(0), thing: comments.Thing = Depends(a_thing), user: User = Depends(require_user), db: Session = Depends(get_db)):
    comments.delete(db, thing, user, comment)
    return go(f"{thing.path}#talk")
