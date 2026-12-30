"""For the day of a tournament: checking in, who has paid, calling a referee, and what's printed or opened in a spreadsheet."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, Response
from sqlalchemy.orm import Session

from .. import arrivals, clubs, paper, play, tournaments, urls, workbook
from ..db import get_db
from ..errors import NotAllowed
from ..lang import many, tr
from ..models import GameTable, Tournament, User
from .deps import FORM, WINDS, current_user, flash, qr, render, require_user, unchanged
from .play_routes import KEEP, a_table, official, who
from .routes import _lost, a_tournament, go, nothing, our_tournament

router = APIRouter()


# ---- checking in, and paying ----------------------------------------------------------------------


@router.get("/tournament/{tid}/check-in")
def check_in_page(request: Request, t: Tournament = Depends(official), user: User = Depends(require_user)):
    if same := unchanged(request, t):
        return same
    address = urls.check_in(t.check_in) if t.checking_in else ""
    return render(request, "check_in.html", user, t=t, role=clubs.role(t.club, user), people=arrivals.expected(t), absent=tournaments.absent(t),
                  address=address, qr=qr(address) if address else "")


@router.post("/tournament/{tid}/check-in", dependencies=FORM)
def tick(open: str = Form(""), came: int = Form(0), away: int = Form(0), paid: int = Form(0), unpaid: int = Form(0),
         t: Tournament = Depends(official), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """What each button on the page does. They say what should be so, as two people may tap the same one."""
    if open:
        arrivals.open_(db, t, open == "yes")
    elif came or away:
        arrivals.arrive(db, arrivals.find(t, came or away), bool(came), official=True)
    elif paid or unpaid:
        if clubs.role(t.club, user) != "organizer":
            raise NotAllowed(tr("Only the club's organizers can do that."))
        arrivals.pay(db, arrivals.find(t, paid or unpaid), user, bool(paid))
    return go(f"{t.path}/check-in")


@router.post("/tournament/{tid}/leave-out", dependencies=FORM)
def leave_out(request: Request, t: Tournament = Depends(our_tournament), db: Session = Depends(get_db)):
    n, lost = tournaments.leave_out(db, t)
    flash(request, many("{n} person is withdrawn. If they still come, change it on the players page.", "{n} people are withdrawn. If they still come, change it on the players page.", n))
    _lost(request, lost)
    return go(f"{t.path}/check-in")


@router.post("/tournament/{tid}/here", dependencies=FORM)
def i_am_here(request: Request, t: Tournament = Depends(a_tournament), user: User = Depends(require_user), db: Session = Depends(get_db)):
    """Somebody with an account checks in on the tournament's own page."""
    mine = tournaments.entry_of(t, user)
    entry = arrivals.find(t, mine.id if mine else 0)
    arrivals.arrive(db, entry, True)
    flash(request, tr("{name}, you're checked in.", name=entry.name))
    return go(t.path)


def at_the_door(code: str, db: Session = Depends(get_db)) -> Tournament:
    t = arrivals.by_code(db, code)
    if t is None:
        raise nothing()
    return t


@router.get("/here/{code}")
def here_page(request: Request, t: Tournament = Depends(at_the_door), user: User | None = Depends(current_user)):
    """What the code at the door leads to. People without an account pick their name."""
    known, people, me = request.session.get("here", []), arrivals.expected(t), tournaments.entry_of(t, user)
    return render(request, "here.html", user, t=t, is_open=arrivals.can_check_in(t), me=me if me in people else None,
                  mine=[e for e in people if e.came_at and (e.id in known or e is me)], people=[e for e in people if not e.came_at])


@router.post("/here/{code}", dependencies=FORM)
def here(request: Request, entry: int = Form(0), undo: int = Form(0), t: Tournament = Depends(at_the_door), user: User | None = Depends(current_user),
         db: Session = Depends(get_db)):
    found, known = arrivals.find(t, entry or undo), request.session.get("here", [])
    if entry:
        arrivals.arrive(db, found, True)
        request.session["here"] = [*(n for n in known if n != found.id), found.id][-KEEP:]
    elif found.id in known or user and found.user_id == user.id:     # only where it was tapped
        arrivals.arrive(db, found, False)
        request.session["here"] = [n for n in known if n != found.id]
    return go(f"/here/{t.check_in}")


# ---- calling a referee ----------------------------------------------------------------------------


@router.post("/tournament/{tid}/round/{n}/table/{m}/call", dependencies=FORM)
def call(table: GameTable = Depends(a_table), who: play.Who = Depends(who), db: Session = Depends(get_db)):
    play.call(db, table, who)
    return go(table.path)


@router.post("/tournament/{tid}/round/{n}/table/{m}/answer", dependencies=FORM)
def answer(done: str = Form(""), back: str = Form(""), table: GameTable = Depends(a_table), who: play.Who = Depends(who), user: User | None = Depends(current_user),
           db: Session = Depends(get_db)):
    play.answer(db, table, who, user.label if user else "", bool(done))
    t, r = table.round.tournament, table.round
    return go({"tournament": t.path, "round": f"{t.path}/round/{r.number}"}.get(back, table.path))


# ---- on paper, and in spreadsheets ----------------------------------------------------------------


PRINTED = ("all", "sign-in", "tables", "names", "sheets", "blank", "results")


@router.get("/tournament/{tid}/print")
def print_page(request: Request, t: Tournament = Depends(official), user: User = Depends(require_user)):
    return render(request, "print.html", user, t=t, what="", r=None, rounds=paper.rounds(t))


@router.get("/tournament/{tid}/print/{what}")
def printed(request: Request, what: str, round: int = 0, t: Tournament = Depends(official), user: User = Depends(require_user)):
    rounds = paper.rounds(t)
    r = next((r for r in rounds if r.number == round), None)
    if what not in PRINTED or r is None and what in ("tables", "names", "sheets") or what == "results" and not t.started:
        raise nothing()
    return render(request, "print.html", user, t=t, what=what, r=r, rounds=rounds, role=clubs.role(t.club, user), expected=paper.expected(t), sorted_places=paper.by_name, board=tournaments.leaderboard(t) if what == "results" else [])


@router.get("/tournament/{tid}/results.xlsx")
def spreadsheet(t: Tournament = Depends(official), user: User = Depends(require_user)):
    data = workbook.make(sheets(t, clubs.role(t.club, user) == "organizer"))
    return Response(data, media_type=workbook.KIND, headers={"Content-Disposition": f'attachment; filename="tournament-{t.id}.xlsx"', "Cache-Control": "no-store"})


def _number(n: float | None) -> float | int | None:
    return None if n is None else int(n) if n == int(n) else round(n, 2)


def sheets(t: Tournament, money: bool) -> list[tuple[str, list[list]]]:
    """`money`: also who has paid."""
    found, winds = [], [tr(w) for w in WINDS]
    if t.started:
        match = t.ranking["ranking"] in ("square-root", "table-points")
        rows = [[tr("Rank"), tr("Number"), tr("Name"), *([tr("Match points")] if match else []), tr("Points"), *(tournaments.round_name(r.number, r.stage) for r in t.started)]]
        for s in tournaments.leaderboard(t):
            total = s.points if t.ranking["ranking"] == "uma" else s.raw
            rows.append([s.rank, s.player.number, s.player.name, *([_number(s.points)] if match else []), _number(total), *map(_number, s.rounds)])
        second = [[s.rank, s.player.number, s.player.name, *([_number(s.points)] if match else []), _number(s.points if t.ranking["ranking"] == "uma" else s.raw), *map(_number, s.rounds)] for s in tournaments.second_board(t)]
        tables = [[tr("Round"), tr("Table"), tr("Wind"), tr("Number"), tr("Name"), tr("Points")]]
        hands = [[tr("Round"), tr("Table"), tr("Hand"), tr("Winner"), tr("Winning tile from"), tr("Hand value"), *winds]]
        for r in t.started:
            for table in r.game_tables:
                names = [seat.entry.name for seat in table.seats]
                points = tournaments.table_points(table)
                tables += [[r.number, table.number, winds[seat.seat], seat.entry.number, seat.entry.name, points.get(seat.entry_id)] for seat in table.seats]
                for n, hand in enumerate(table.hands, 1):
                    winner, discarder = hand.result["winner"], hand.result.get("discarder")
                    hands.append([r.number, table.number, n, tr("Nobody won") if winner is None else names[winner],
                                  None if winner is None else tr("self-drawn") if discarder is None else names[discarder], hand.value or None, *hand.changes])
        found += [(tr("Results"), rows), *([(tr("Second chance"), [rows[0], *second])] if second else []), (tr("Tables"), tables), (tr("Hands"), hands)]
        if penalties := [[r.number, p.entry.name, p.points, p.reason] for r in t.started for p in r.penalties if not p.removed_by]:
            found.append((tr("Penalties"), [[tr("Round"), tr("Name"), tr("Points"), tr("Reason")], *penalties]))
    fee = money and bool(t.fee)
    found.append((tr("Players"), [[tr("Number"), tr("Name"), tr("Status"), tr("Here"), *([tr("Paid")] if fee else [])],
                                  *([e.number, e.name, tr(tournaments.KINDS[e.kind]), tr("Yes") if e.came_at else None, *([tr("Yes") if e.paid_at else None] if fee else [])] for e in t.entries)]))
    return found
