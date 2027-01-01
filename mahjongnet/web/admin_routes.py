"""The pages for the server's admins. Each needs their powers: without them, they're asked to turn them on first."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from starlette.background import BackgroundTask

from .. import accounts, admin, backups, clubs, following, partners, ratelimit, urls
from ..config import settings
from ..db import get_db
from ..errors import ServiceError
from ..lang import tr
from ..models import Club, User
from .deps import FORM, address, flash, log, qr, render
from .routes import admin as an_admin
from .routes import go, nothing

router = APIRouter(prefix="/admin")
PAGE = Query(1, ge=1, le=100_000)


def somebody(name: str, _: User = Depends(an_admin), db: Session = Depends(get_db)) -> User:
    found = accounts.find(db, name)
    if found is None:
        raise nothing()
    return found


@router.get("/overview")
def overview(request: Request, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    return render(request, "admin_overview.html", user, tab="overview", health=backups.health(db), numbers=admin.numbers(db), notes=admin.notes(db, most=10)[0], WHAT=admin.WHAT)


@router.get("/log")
def log_page(request: Request, page: int = PAGE, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    found, more = admin.notes(db, page)
    return render(request, "admin_log.html", user, tab="log", notes=found, more=more, page=page, WHAT=admin.WHAT)


@router.get("/people")
def people(request: Request, q: str = "", show: str = "", page: int = PAGE, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    found, more = admin.people(db, q, show, page)
    return render(request, "admin_people.html", user, tab="people", found=found, roles=admin.roles(db, found), more=more, page=page, q=q[:80],
                  show=show if show in admin.SHOW else "", SHOW=admin.SHOW)


def _person(request: Request, db: Session, user: User, person: User, link: str = ""):
    response = render(request, "admin_person.html", user, tab="people", person=person, roles=admin.roles(db, [person])[person.id], link=link, code=qr(link) if link else "", RESET_DAYS=accounts.RESET_DAYS,
                      every_club=db.scalars(select(Club).where(Club.local).order_by(func.lower(Club.title), Club.id)).all())
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/people/{name}")
def person_page(request: Request, person: User = Depends(somebody), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    return _person(request, db, user, person)


@router.post("/people/{name}/password", dependencies=FORM)
def reset_password(request: Request, person: User = Depends(somebody), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    """The link is shown once, on this page only."""
    return _person(request, db, user, person, urls.reset(admin.reset_password(db, user, person)))


@router.post("/people/{name}/club", dependencies=FORM)
def change_club(request: Request, club: str = Form(""), role: str = Form(""), person: User = Depends(somebody), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    """`role`: "" takes them out of the club."""
    found = clubs.find(db, club)
    if found is None:
        raise nothing()
    admin.set_club_role(db, user, found, person.username, role)
    flash(request, tr("Saved."))
    return go(f"/admin/people/{person.username}")


@router.post("/people/{name}/{what}", dependencies=FORM)
def change_person(request: Request, what: str, on: str = Form(""), person: User = Depends(somebody), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    if what == "logout":
        admin.log_out(db, user, person)
    elif change := {"admin": admin.set_admin, "clubs": admin.set_founder, "bot": admin.set_bot, "suspend": admin.suspend}.get(what):
        change(db, user, person, bool(on))
    else:
        raise nothing()
    flash(request, tr("Saved."))
    return go(f"/admin/people/{person.username}")


@router.get("/clubs")
def clubs_page(request: Request, page: int = PAGE, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    found = db.scalars(select(Club).where(Club.local).options(selectinload(Club.roles), selectinload(Club.tournaments)).order_by(func.lower(Club.title), Club.id)
                       .offset((page - 1) * admin.PER_PAGE).limit(admin.PER_PAGE + 1)).all()
    return render(request, "admin_clubs.html", user, tab="clubs", found=found[:admin.PER_PAGE], more=len(found) > admin.PER_PAGE, page=page)


@router.get("/servers")
def servers_page(request: Request, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    return render(request, "admin_servers.html", user, tab="servers", servers=following.servers(db), blocked=following.blocked(db), partners=partners.every(db))


@router.post("/servers", dependencies=FORM)
def block_server(request: Request, domain: str = Form(""), why: str = Form(""), on: str = Form(""), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    following.block(db, user, domain, why, bool(on))
    flash(request, tr("Saved."))
    return go("/admin/servers")


@router.post("/servers/partners", dependencies=FORM)
def partner_server(request: Request, domain: str = Form(""), on: str = Form(""), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    if on:
        partner = partners.add(db, user, domain)
        flash(request, tr("Added, but its leaderboard couldn't be fetched yet. It's tried again every hour.") if partner.error else tr("Saved."), "warn" if partner.error else "info")
    else:
        partners.remove(db, user, domain)
    return go("/admin/servers")


def _backups(request: Request, db: Session, user: User, status: int = 200, **ctx):
    response = render(request, "admin_backups.html", user, status=status, tab="backups", health=backups.health(db), **ctx)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/backups")
def backups_page(request: Request, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    return _backups(request, db, user)


@router.post("/backups", dependencies=FORM)
def download_backup(request: Request, password: str = Form(""), which: str = Form(""), new_password: str = Form("", alias="lock"), again: str = Form(""),
                    user: User = Depends(an_admin), db: Session = Depends(get_db)):
    """Somebody who finds an admin's phone unlocked can't do it, as it asks for the password again."""
    key = (user.username, address(request))
    if wait := ratelimit.wrong_passwords_account.wait(key):
        return _backups(request, db, user, 429, error=tr("Too many wrong passwords. Try again in {time}.", time=ratelimit.minutes(wait)), which=which)
    if accounts.log_in(db, user.username, password) is None:
        ratelimit.wrong_passwords_account.count(key)
        return _backups(request, db, user, 403, error=tr("That isn't your password now."), which=which)
    if new_password or again:
        try:
            if new_password != again:
                raise ServiceError(tr("The two passwords aren't the same."))
            accounts.check_password(new_password, user.username)
        except ServiceError as e:
            return _backups(request, db, user, e.status, error=e.message, which=which)
    if wait := ratelimit.backups.wait(user.id):
        return _backups(request, db, user, 429, error=tr("That's many downloads in a short time. Try again in {time}.", time=ratelimit.minutes(wait)), which=which)
    ratelimit.backups.count(user.id)
    try:
        found = backups.for_download(which, new_password)
    except backups.BackupError as e:
        log.error("A backup for a download couldn't be made: %s", e)
        return _backups(request, db, user, 500, error=tr("The backup couldn't be made. Maybe the server's disk is full."), which=which)
    if found is None:
        raise nothing()
    path, name = found
    try:
        admin.note(db, user, "backup")
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    log.warning("@%s downloads a backup", user.username)
    return FileResponse(path, media_type="application/octet-stream", filename=name, headers={"Cache-Control": "no-store"}, background=BackgroundTask(path.unlink, missing_ok=True))


@router.get("/settings")
def settings_page(request: Request, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    return render(request, "admin_settings.html", user, tab="settings", values={key: getattr(settings, key) for key in admin.SETTINGS}, changed=admin.changed(db))


@router.post("/settings", dependencies=FORM)
def change_settings(request: Request, name: str = Form(""), contact: str = Form(""), source_url: str = Form(""), open_signups: str = Form(""),
                    open_invites: str = Form(""), open_clubs: str = Form(""), federation: str = Form(""), clubs_per_day: str = Form(""), user: User = Depends(an_admin), db: Session = Depends(get_db)):
    admin.change_settings(db, user, {"name": name, "contact": contact, "source_url": source_url, "open_signups": open_signups, "open_invites": open_invites,
                                     "open_clubs": open_clubs, "federation": federation, "clubs_per_day": clubs_per_day})
    flash(request, tr("Saved."))
    return go("/admin/settings")


@router.post("/settings/reset", dependencies=FORM)
def reset_settings(request: Request, user: User = Depends(an_admin), db: Session = Depends(get_db)):
    admin.change_settings(db, user, None)
    flash(request, tr("Saved."))
    return go("/admin/settings")
