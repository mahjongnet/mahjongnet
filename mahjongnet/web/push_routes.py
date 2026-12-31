"""Turning notifications on and off."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import push, ratelimit
from ..config import settings
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import User
from .deps import FORM, flash, forget_device, known_device, offer_answered, render, require_user
from .play_routes import SCRIPT, sent
from .routes import go

router = APIRouter()


@router.get("/settings/notifications")
def notifications_page(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "notifications.html", user, key=push.public_key(db), known=known_device(request, user, db), devices=push.of(db, user), kinds=push.KINDS)


@router.post("/settings/notifications", dependencies=FORM)
def choose_notifications(request: Request, kind: list[str] = Form([]), user: User = Depends(require_user), db: Session = Depends(get_db)):
    push.choose(db, user, kind)
    flash(request, tr("Saved."))
    return go("/settings/notifications")


@router.post("/settings/notifications/on", dependencies=SCRIPT)
def notifications_on(request: Request, body: dict = Depends(sent), user: User = Depends(require_user), db: Session = Depends(get_db)):
    offset = body.get("offset")
    old = known_device(request, user, db)
    device = push.add(db, user, *(str(body.get(key) or "") for key in ("address", "key", "auth")), offset if type(offset) is int else 0)
    if old and old.id != device.id:
        db.delete(old)
        db.commit()
    request.session["device"] = device.id
    return {"on": True}


@router.post("/settings/notifications/off", dependencies=SCRIPT)
def notifications_off(request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    forget_device(request, db)
    return {"on": False}


@router.post("/settings/device/answered", dependencies=SCRIPT)
def answered(request: Request, user: User = Depends(require_user)):
    offer_answered(request, user)
    return {"offer": False}


@router.post("/settings/notifications/test", dependencies=SCRIPT)
def try_notifications(user: User = Depends(require_user), db: Session = Depends(get_db)):
    if wait := ratelimit.tries.wait(user.id):
        raise ServiceError(tr("Try again in {time}.", time=ratelimit.minutes(wait)), 429)
    ratelimit.tries.count(user.id)
    return {"devices": push.tell(db, [user.id], "", lambda: (settings.name, tr("Notifications work on this device.")), "/settings/notifications")}
