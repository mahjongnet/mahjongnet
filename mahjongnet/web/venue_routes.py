"""The pages of venues, and where people and clubs say in which city they are."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from sqlalchemy.orm import Session

from .. import clubs, nights, venues, watching
from ..db import get_db
from ..errors import NotAllowed, ServiceError
from ..lang import tr
from ..models import Club, User, Venue
from .deps import FORM, current_user, flash, render, require_user, safe_path
from .routes import go, nothing, our_club

router = APIRouter()


def a_venue(number: int, db: Session = Depends(get_db)) -> Venue:
    venue = venues.find(db, number)
    if venue is None:
        raise nothing()
    return venue


def our_venue(venue: Venue = Depends(a_venue), user: User = Depends(require_user)) -> Venue:
    if not venues.may_change(venue, user):
        raise NotAllowed(tr("Only the venue's owner and its club's organizers can change it."))
    return venue


def the_form(name: str = Form(""), country: str = Form(""), province: str = Form(""), city: str = Form(""), address: str = Form(""), hours: str = Form(""), fee: str = Form(""), fee_per: str = Form(""), about: str = Form(""), link: str = Form(""), club: str = Form(""), at: str = Form("")) -> dict[str, str]:
    return {"name": name, "country": country, "province": province, "city": city, "address": address, "hours": hours, "fee": fee, "fee_per": fee_per, "about": about, "link": link, "club": club, "at": at}


def _form(request: Request, user: User, db: Session, venue: Venue | None, values: dict[str, str], back: str = "", home: User | Club | Venue | None = None, **ctx):
    return render(request, "venue_form.html", user, venue=venue, values=values, clubs=venues.clubs_for(db, user, venue), towns=venues.towns(db), back=back, start=venues.around(db, venue or home), **ctx)


@router.get("/venues")
def venues_page(request: Request, q: str = "", user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    groups = venues.nearest(db, user, text=q)
    return render(request, "venues.html", user, groups=groups, pins=venues.pins(groups), q=q[:80])


@router.get("/venues/new")
def new_venue_page(request: Request, club: str = "", back: str = "", user: User = Depends(require_user), db: Session = Depends(get_db)):
    """`back`: the form that they came from, to choose it there."""
    mine = [role.club for role in clubs.of_user(db, user)]
    runs = next((c for c in venues.clubs_for(db, user) if c.name == club), None)
    home = next((one for one in (runs, user, *mine) if one is not None and one.city), None)
    return _form(request, user, db, None, venues.values_of(None, home) | {"club": runs.name if runs else ""}, back and safe_path(back), home)


@router.post("/venues/new", dependencies=FORM)
def new_venue(request: Request, values: dict = Depends(the_form), back: str = Form(""), user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        venue = venues.save(db, user, None, values)
    except ServiceError as e:
        db.rollback()
        return _form(request, user, db, None, values, back and safe_path(back), user, status=e.status, error=e.message)
    flash(request, tr("The venue is in the list now."))
    if back:
        path = safe_path(back)
        return go(f"{path}{'&' if '?' in path else '?'}venue={venue.id}")
    return go(venue.path)


@router.get("/venues/{number}")
def venue_page(request: Request, venue: Venue = Depends(a_venue), user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    records, _ = watching.log(db, venue=venue)
    return render(request, "venue.html", user, venue=venue, maps=venues.maps(venue), events=nights.at(db, venue), records=records[:10], can_change=venues.may_change(venue, user), can_assign=venues.may_assign(venue, user))


@router.get("/venues/{number}/edit")
def edit_venue_page(request: Request, venue: Venue = Depends(our_venue), user: User = Depends(require_user), db: Session = Depends(get_db)):
    return _form(request, user, db, venue, venues.values_of(venue))


@router.post("/venues/{number}/edit", dependencies=FORM)
def edit_venue(request: Request, venue: Venue = Depends(our_venue), values: dict = Depends(the_form), user: User = Depends(require_user), db: Session = Depends(get_db)):
    try:
        venues.save(db, user, venue, values)
    except ServiceError as e:
        db.rollback()
        return _form(request, user, db, venue, values, status=e.status, error=e.message)
    flash(request, tr("Saved."))
    return go(venue.path)


@router.post("/venues/{number}/owner", dependencies=FORM)
def assign(request: Request, username: str = Form(""), venue: Venue = Depends(a_venue), user: User = Depends(require_user), db: Session = Depends(get_db)):
    person = venues.assign(db, user, venue, username)
    flash(request, tr("{name} owns this venue now.", name=person.label))
    return go(venue.path)


@router.post("/venues/{number}/delete", dependencies=FORM)
def delete(request: Request, sure: str = Form(""), venue: Venue = Depends(our_venue), user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not sure:
        raise ServiceError(tr("Tick the box to delete it."))
    venues.delete(db, user, venue)
    flash(request, tr("The venue is deleted."))
    return go("/venues")


# ---- where people and clubs are -------------------------------------------------------------------


def the_city(country: str = Form(""), province: str = Form(""), city: str = Form("")) -> dict[str, str]:
    return {"country": country, "province": province, "city": city}


@router.post("/settings/city", dependencies=FORM)
def set_city(request: Request, values: dict = Depends(the_city), user: User = Depends(require_user), db: Session = Depends(get_db)):
    venues.set_home(db, user, values)
    flash(request, tr("Saved."))
    return go("/settings")


@router.post("/c/{name}/city", dependencies=FORM)
def set_club_city(request: Request, values: dict = Depends(the_city), club: Club = Depends(our_club), db: Session = Depends(get_db)):
    venues.set_home(db, club, values)
    flash(request, tr("Saved."))
    return go(club.path)
