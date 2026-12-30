"""The tools: a hand calculator, and two kinds of questions to practice with. They need no account, and keep nothing.

A question's number, the answer and how many were right so far are in the address."""

from __future__ import annotations

import random
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from .. import practice, tournaments
from ..errors import ScoreError
from ..models import User
from ..scoring.tiles import NUMBER, TILES
from .deps import current_user, render
from .play_routes import from_script, sent
from .routes import go, nothing

router = APIRouter(prefix="/tools")
Number = Annotated[int | None, Query(ge=0, lt=practice.QUESTIONS)]
Count = Annotated[int, Query(ge=0, le=100_000)]


def a_ruleset(ruleset: str, request: Request) -> str:
    """The next tool starts with it, too."""
    if ruleset not in tournaments.RULESETS:
        raise nothing()
    if request.method == "GET" and request.session.get("tools") != ruleset:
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
    return render(request, "calculator.html", user, ruleset=ruleset, lucky=[tournaments.RULES[ruleset].PATTERNS[key] for key in practice.LUCKY[ruleset]])


@router.post("/calculator/{ruleset}", dependencies=[Depends(from_script)])
def calculate(request: Request, ruleset: str = Depends(a_ruleset), data: dict = Depends(sent), user: User | None = Depends(current_user)):
    """The part of the page that says what the hand is worth, or why it isn't."""
    try:
        found, why = practice.worth(ruleset, data), ""
    except ScoreError as e:
        found, why = None, e.message
    return render(request, "calculator_worth.html", user, ruleset=ruleset, worth=found, why=why)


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
    best, mine = puzzle.throws[0], next((t for t in puzzle.throws if t.tile == NUMBER.get(a)), None)
    if mine:
        right, of = right + (mine is best), of + 1
    # The best ones, and the answer if it isn't among them.
    shown = [t for i, t in enumerate(puzzle.throws) if i < 3 or t is mine] if mine else []
    return render(request, "throw.html", user, level=level, n=n, hand=puzzle.hand, best=best, mine=mine, shown=shown, right=right, of=of, TILE=TILES, LEVELS=practice.LEVELS)
