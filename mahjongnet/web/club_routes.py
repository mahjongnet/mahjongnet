"""What a club has besides its tournaments: a calendar, statistics and a hall of fame. The whole server has one of those, too."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from .. import club_statistics, clubs, nights, records
from ..db import get_db
from ..lang import many, tr
from ..models import Club, GameNight, Tournament, User
from . import sharing
from .deps import FORM, current_user, flash, render, require_user
from .routes import a_club, a_tournament, go, nothing, our_club

router = APIRouter()


def a_night(number: int, club: Club = Depends(a_club)) -> GameNight:
    night = nights.find(club, number)
    if night is None:
        raise nothing()
    return night


def our_night(night: GameNight = Depends(a_night), club: Club = Depends(our_club)) -> GameNight:
    return night


def the_form(title: str = Form(""), date: str = Form(""), time: str = Form(""), until: str = Form(""), place: str = Form(""), about: str = Form("")) -> dict[str, str]:
    return {"title": title, "date": date, "time": time, "until": until, "place": place, "about": about}


# ---- the calendar ---------------------------------------------------------------------------------


@router.get("/c/{name}/calendar")
def calendar_page(request: Request, month: str = "", club: Club = Depends(a_club), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    first = nights.month(month)
    items = nights.of_month(db, club, first)
    return render(request, "calendar.html", user, club=club, role=clubs.role(club, user), first=first, items=items, days={int(item.date[8:]) for item in items}, weeks=nights.weeks(first),
                  before=nights.moved(first, -1), after=nights.moved(first, 1))


@router.get("/c/{name}/events/new")
def new_night_page(request: Request, copy: int = 0, club: Club = Depends(our_club), user: User = Depends(require_user)):
    return render(request, "night_form.html", user, club=club, night=None, values=nights.values_of(nights.find(club, copy), again=True))


@router.post("/c/{name}/events/new", dependencies=FORM)
def new_night(club: Club = Depends(our_club), values: dict = Depends(the_form), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return go(nights.create(db, club, user, values).path)


@router.get("/c/{name}/events/{number}")
def night_page(request: Request, night: GameNight = Depends(a_night), user: User | None = Depends(current_user)):
    return render(request, "night.html", user, club=night.club, night=night, role=clubs.role(night.club, user), over=nights.is_over(night), sees=nights.sees_who(night, user),
                  me=user is not None and any(a.user_id == user.id for a in night.coming), post="" if night.cancelled else sharing.night_text(night))


@router.get("/c/{name}/events/{number}/edit")
def edit_night_page(request: Request, night: GameNight = Depends(our_night), user: User = Depends(require_user)):
    return render(request, "night_form.html", user, club=night.club, night=night, values=nights.values_of(night))


@router.post("/c/{name}/events/{number}/edit", dependencies=FORM)
def edit_night(request: Request, night: GameNight = Depends(our_night), values: dict = Depends(the_form), db: Session = Depends(get_db)):
    nights.change(db, night, values)
    flash(request, tr("Saved."))
    return go(night.path)


@router.post("/c/{name}/events/{number}/coming", dependencies=FORM)
def coming(night: GameNight = Depends(a_night), come: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    nights.come(db, night, user, come == "yes")
    return go(night.path)


@router.post("/c/{name}/events/{number}/cancel", dependencies=FORM)
def cancel_night(night: GameNight = Depends(our_night), off: str = Form(""), db: Session = Depends(get_db)):
    nights.cancel(db, night, off == "yes")
    return go(night.path)


@router.post("/c/{name}/events/{number}/delete", dependencies=FORM)
def delete_night(request: Request, night: GameNight = Depends(our_night), db: Session = Depends(get_db)):
    path = f"{night.club.path}/calendar?month={night.date[:7]}"
    flash(request, many("Deleted. One person had said they were coming.", "Deleted. {n} people had said they were coming.", len(night.coming)) if night.coming else tr("Deleted."))
    nights.delete(db, night)
    return go(path)


def _file(of: Tournament | GameNight) -> Response:
    return Response(nights.ics(of), media_type="text/calendar", headers={"content-disposition": 'attachment; filename="mahjong.ics"'})


@router.get("/c/{name}/events/{number}/calendar.ics")
def night_file(night: GameNight = Depends(a_night)):
    return _file(night)


@router.get("/tournament/{tid}/calendar.ics")
def tournament_file(t: Tournament = Depends(a_tournament)):
    return _file(t)


# ---- statistics and records -----------------------------------------------------------------------


@router.get("/c/{name}/statistics")
def club_statistics_page(request: Request, ruleset: str = "", club: Club = Depends(a_club), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    found = club_statistics.of(db, club, ruleset)
    return render(request, "club_statistics.html", user, club=club, s=found, patterns=records.ruleset_patterns(found.ruleset),
                  members=len(club.roles) if all(clubs.shows(club, r, user) for r in club.roles) else None)


@router.get("/hall-of-fame")
def hall_page(request: Request, ruleset: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    return _hall(request, None, ruleset, user, db)


@router.get("/c/{name}/hall-of-fame")
def club_hall_page(request: Request, ruleset: str = "", club: Club = Depends(a_club), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    return _hall(request, club, ruleset, user, db)


def _hall(request: Request, club: Club | None, ruleset: str, user: User | None, db: Session):
    hall = records.of(db, club, ruleset)
    return render(request, "hall.html", user, club=club, hall=hall, kinds=records.KINDS, patterns=records.ruleset_patterns(hall.ruleset))
