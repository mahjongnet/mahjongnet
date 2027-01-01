"""What a club has besides its tournaments: a calendar, statistics and a hall of fame. The whole server has one of those, too."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from .. import club_statistics, clubs, comments, nights, records, seasons, venues
from ..db import get_db
from ..lang import many, tr
from ..errors import ServiceError
from ..models import Club, GameNight, Season, Tournament, User
from . import sharing
from .deps import FORM, current_user, flash, render, require_user
from .routes import _points, a_club, a_tournament, go, nothing, our_club

router = APIRouter()


def a_night(number: int, club: Club = Depends(a_club)) -> GameNight:
    night = nights.find(club, number)
    if night is None:
        raise nothing()
    return night


def our_night(night: GameNight = Depends(a_night), club: Club = Depends(our_club)) -> GameNight:
    return night


def the_form(title: str = Form(""), date: str = Form(""), time: str = Form(""), until: str = Form(""), venue: str = Form(""), place: str = Form(""), about: str = Form(""), every: str = Form(""), ends: str = Form("")) -> dict[str, str]:
    return {"title": title, "date": date, "time": time, "until": until, "venue": venue, "place": place, "about": about, "every": every, "ends": ends}


# ---- the calendar ---------------------------------------------------------------------------------


@router.get("/calendar")
def calendar_page(request: Request, month: str = "", whose: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    """Of all one's clubs, or of all that there are."""
    mine = [role.club for role in clubs.of_user(db, user)] if user else []
    everything = not mine or whose == "all"
    return _calendar(request, user, month, None if everything else mine, db, club=None, role="", mine=bool(mine), whose="all" if everything else "mine")


@router.get("/c/{name}/calendar")
def club_calendar_page(request: Request, month: str = "", club: Club = Depends(a_club), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    return _calendar(request, user, month, [club], db, club=club, role=clubs.role(club, user))


def _calendar(request: Request, user: User | None, month: str, of: list[Club] | None, db: Session, **more):
    first = nights.month(month)
    items = nights.of_month(db, first, of, None if more["club"] else user)
    return render(request, "calendar.html", user, **more, first=first, items=items, days={int(item.date[8:]) for item in items}, weeks=nights.weeks(first),
                  before=nights.moved(first, -1), after=nights.moved(first, 1))


def _guests(night: GameNight | None) -> list[str]:
    return [guest.club.name for guest in night.guests] if night else []


@router.get("/c/{name}/events/new")
def new_night_page(request: Request, copy: int = 0, venue: str = "", club: Club = Depends(our_club), user: User = Depends(require_user), db: Session = Depends(get_db)):
    values = nights.values_of(nights.find(club, copy), again=True)
    return render(request, "night_form.html", user, club=club, night=None, values=values | ({"venue": venue} if venue else {}), every=nights.EVERY, groups=venues.nearest(db, user, club), others=nights.others(db, club), invited=_guests(nights.find(club, copy)))


@router.post("/c/{name}/events/new", dependencies=FORM)
def new_night(club: Club = Depends(our_club), values: dict = Depends(the_form), invited: list[str] = Form([]), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return go(nights.create(db, club, user, values, invited).path)


@router.get("/c/{name}/events/{number}")
def night_page(request: Request, night: GameNight = Depends(a_night), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    return render(request, "night.html", user, club=night.club, talk=comments.of(db, night, user), night=night, role=clubs.role(night.club, user), every=nights.EVERY, over=nights.has_ended(night), sees=nights.sees_who(night, user),
                  me=user is not None and any(a.user_id == user.id for a in night.coming), post="" if night.cancelled else sharing.night_text(night),
                  guests=nights.guests_of(night), unanswered=[g.club for g in night.guests if not g.accepted], run=[g for g in night.guests if clubs.role(g.club, user) == "organizer"], can_play=nights.can_play(night), points=_points)


@router.get("/c/{name}/events/{number}/edit")
def edit_night_page(request: Request, venue: str = "", night: GameNight = Depends(our_night), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return render(request, "night_form.html", user, club=night.club, night=night, values=nights.values_of(night) | ({"venue": venue} if venue else {}), every=nights.EVERY, groups=venues.nearest(db, user, night.club),
                  others=nights.others(db, night.club), invited=_guests(night))


@router.post("/c/{name}/events/{number}/edit", dependencies=FORM)
def edit_night(request: Request, night: GameNight = Depends(our_night), values: dict = Depends(the_form), after: str = Form(""), invited: list[str] = Form([]), user: User = Depends(require_user), db: Session = Depends(get_db)):
    nights.change(db, night, values, bool(after), user, invited)
    flash(request, tr("Saved."))
    return go(night.path)


@router.post("/c/{name}/events/{number}/answer", dependencies=FORM)
def answer_invitation(request: Request, night: GameNight = Depends(a_night), guest: str = Form(""), yes: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """By an organizer of a club that's invited."""
    club = clubs.find(db, guest) if guest else None
    if club is None:
        raise nothing()
    if clubs.role(club, user) != "organizer":
        raise ServiceError(tr("Only the club's organizers can do that."), 403)
    nights.answer(db, night, club, bool(yes), user.id)
    flash(request, tr("It's in your club's calendar now.") if yes else tr("It's not in your club's calendar."))
    return go(night.path if yes else club.path)


@router.post("/c/{name}/events/{number}/coming", dependencies=FORM)
def coming(night: GameNight = Depends(a_night), come: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    nights.come(db, night, user, come == "yes")
    return go(night.path)


@router.post("/c/{name}/events/{number}/cancel", dependencies=FORM)
def cancel_night(night: GameNight = Depends(our_night), off: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    nights.cancel(db, night, off == "yes", user.id)
    return go(night.path)


@router.post("/c/{name}/events/{number}/stop", dependencies=FORM)
def stop_repeating(request: Request, night: GameNight = Depends(our_night), user: User = Depends(require_user), db: Session = Depends(get_db)):
    people = nights.stop(db, night, user.id)
    flash(request, many("This is the last one now. One person had said they were coming to a later one.", "This is the last one now. {n} people had said they were coming to a later one.", people) if people
          else tr("This is the last one now."))
    return go(night.path)


@router.post("/c/{name}/events/{number}/delete", dependencies=FORM)
def delete_night(request: Request, night: GameNight = Depends(our_night), user: User = Depends(require_user), db: Session = Depends(get_db)):
    path = f"{night.club.path}/calendar?month={night.date[:7]}"
    flash(request, many("Deleted. One person had said they were coming.", "Deleted. {n} people had said they were coming.", len(night.coming)) if night.coming else tr("Deleted."))
    nights.delete(db, night, user.id)
    return go(path)


def _file(of: Tournament | GameNight) -> Response:
    return Response(nights.ics(of), media_type="text/calendar", headers={"content-disposition": 'attachment; filename="mahjong.ics"'})


@router.get("/c/{name}/events/{number}/calendar.ics")
def night_file(night: GameNight = Depends(a_night)):
    return _file(night)


@router.get("/tournament/{tid}/calendar.ics")
def tournament_file(t: Tournament = Depends(a_tournament)):
    return _file(t)


# ---- seasons --------------------------------------------------------------------------------------


def our_season(number: int, club: Club = Depends(our_club)) -> Season:
    season = seasons.find(club, number)
    if season is None:
        raise nothing()
    return season


def season_form(name_: str = Form("", alias="title"), starts: str = Form(""), ends: str = Form(""), counts: str = Form(""), least: str = Form("")) -> dict[str, str]:
    return {"name": name_, "starts": starts, "ends": ends, "counts": counts, "least": least}


@router.get("/c/{name}/seasons")
def seasons_page(request: Request, club: Club = Depends(our_club), user: User = Depends(require_user)):
    return render(request, "seasons.html", user, club=club, season=None, values=seasons.values_of(club, None), counts=seasons.COUNTS)


@router.post("/c/{name}/seasons", dependencies=FORM)
def new_season(club: Club = Depends(our_club), values: dict = Depends(season_form), db: Session = Depends(get_db)):
    return go(seasons.save(db, club, None, values).path)


@router.get("/c/{name}/seasons/{number}")
def season_page(request: Request, season: Season = Depends(our_season), user: User = Depends(require_user)):
    return render(request, "seasons.html", user, club=season.club, season=season, values=seasons.values_of(season.club, season), counts=seasons.COUNTS)


@router.post("/c/{name}/seasons/{number}", dependencies=FORM)
def change_season(request: Request, season: Season = Depends(our_season), values: dict = Depends(season_form), db: Session = Depends(get_db)):
    seasons.save(db, season.club, season, values)
    flash(request, tr("Saved."))
    return go(season.path)


@router.post("/c/{name}/seasons/{number}/delete", dependencies=FORM)
def delete_season(request: Request, season: Season = Depends(our_season), db: Session = Depends(get_db)):
    path = f"{season.club.path}/seasons"
    seasons.delete(db, season)
    flash(request, tr("Deleted."))
    return go(path)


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
    return render(request, "hall.html", user, club=club, hall=hall, champions=seasons.champions(db, club) if club else [], kinds=records.KINDS, patterns=records.ruleset_patterns(hall.ruleset))
