"""The tools: a hand calculator, and two kinds of questions to practice with. They need no account, and keep nothing.

A question's number, the answer and how many were right so far are in the address."""

from __future__ import annotations

import random
from dataclasses import asdict
from types import SimpleNamespace
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from .. import practice, tournaments
from ..lang import tr
from ..models import User
from ..scoring import deals
from ..scoring.tiles import TILES
from .deps import WINDS, current_user, render
from .play_routes import for_script
from .routes import go, nothing

router = APIRouter(prefix="/tools")
Number = Annotated[int | None, Query(ge=0, lt=practice.QUESTIONS)]
Count = Annotated[int, Query(ge=0, le=100_000)]


def a_ruleset(ruleset: str, request: Request) -> str:
    """The next tool starts with it, too."""
    if ruleset not in tournaments.RULESETS:
        raise nothing()
    if request.session.get("tools") != ruleset:
        request.session["tools"] = ruleset
    return ruleset


@router.get("")
def tools_page(request: Request, user: User | None = Depends(current_user)):
    return render(request, "tools.html", user)


@router.get("/calculator")
@router.get("/practice")
def with_a_ruleset(request: Request):
    """The one that they had last."""
    last = request.session.get("tools")
    return go(f"{request.url.path}/{last if last in tournaments.RULESETS else next(iter(tournaments.RULESETS))}")


@router.get("/calculator/{ruleset}")
def calculator(request: Request, ruleset: str = Depends(a_ruleset), user: User | None = Depends(current_user)):
    """The form for a hand, without a game. The phone works out hands by itself, so this also works without a connection."""
    rules = tournaments.RULES[ruleset]
    t = SimpleNamespace(ruleset=ruleset, scoring=asdict(rules.Options(**({"red_fives": "yes"} if ruleset == "riichi" else {}))))
    data = for_script(t, f"/tools/calculator/{ruleset}", 16, [tr(w) for w in WINDS])
    data["trial"] = True
    data["texts"] |= {"unfinished": tr("Your last hand isn't finished yet."), "read": tr("Tiles found: {n}. Check them against the photo."),
                      "rounds": [tr("{wind} round", wind=tr(w)) for w in WINDS]}
    return render(request, "calculator.html", user, t=t, data=data, state=deals.states(ruleset, [])[0])


@router.get("/practice/{ruleset}")
def practice_page(request: Request, ruleset: str = Depends(a_ruleset), n: Number = None, a: int | None = None, right: Count = 0, of: Count = 0, user: User | None = Depends(current_user)):
    n = random.randrange(practice.QUESTIONS) if n is None else n
    q = practice.question(ruleset, n)
    answer = a if a in q.choices else None
    if answer is not None:
        right, of = right + (answer == q.worth.points), of + 1
    return render(request, "practice.html", user, ruleset=ruleset, n=n, q=q, answer=answer, right=right, of=of)


@router.get("/throw")
def throw_page(request: Request, level: str = "easy", n: Number = None, a: str = "", right: Count = 0, of: Count = 0, user: User | None = Depends(current_user)):
    if level not in practice.LEVELS:
        raise nothing()
    n = random.randrange(practice.QUESTIONS) if n is None else n
    puzzle = practice.puzzle(level, n)
    best, mine = puzzle.throws[0], next((t for t in puzzle.throws if a == ("kong-" if t.kong else "") + TILES[t.tile]), None)
    if mine:
        right, of = right + (mine is best), of + 1
    # The best ones, and if they aren't among them the answer and the kong.
    shown = [t for i, t in enumerate(puzzle.throws) if i < 3 or t is mine or t.kong] if mine else []
    return render(request, "throw.html", user, level=level, n=n, hand=puzzle.hand, best=best, mine=mine, shown=shown, kongs=[TILES[t.tile] for t in puzzle.throws if t.kong], right=right, of=of, TILE=TILES, LEVELS=practice.LEVELS)
