"""What's in the picture of a game's results that people can share. static/share.js draws it."""

from __future__ import annotations

from urllib.parse import urlsplit

from .. import casual, tournaments
from ..config import settings
from ..lang import many, tr
from ..models import CasualGame, Tournament
from .deps import day, ranked, standing

ROWS = 10


def _picture(title: str, about: list[str], headline: str, rows: list[tuple[int, str, str]], club) -> dict:
    left = len(rows) - ROWS
    if left == 1:                                                    # there's room for one more, instead of saying so
        left = 0
    return {"title": title, "about": [line for line in about if line], "headline": headline, "rows": rows[:ROWS] if left > 0 else rows,
            "more": tr("and {n} more", n=left) if left > 0 else "", "logo": club.logo_path if club and club.logo else "",
            "site": settings.name, "address": urlsplit(settings.base_url).netloc}


def of_game(game: CasualGame) -> dict | None:
    """Once it has ended."""
    hands = len(game.hands)
    if not game.ended_at or not hands:
        return None
    about = [tr("Casual play") if game.club else "", f"{day(game.ended_at.date().isoformat())} · {tournaments.RULESETS[game.ruleset]} · {many('{n} hand', '{n} hands', hands)}"]
    return _picture(game.club.title if game.club else tr("Casual play"), about, tr("Final scores"),
                    [(s.rank, s.player.label, standing(s.points, game)) for s in casual.totals(game) if s.hands], game.club)


def of_tournament(t: Tournament, board) -> dict | None:
    """Between rounds and at the end, as everything can still change while one is played."""
    if not t.started or t.open_round:
        return None
    ranking = t.ranking["ranking"]
    about = [t.club.title, " · ".join(filter(None, [day(t.date), t.place, tournaments.RULESETS[t.ruleset]]))]
    headline = tr("Final results") if t.finished_at else tr("After round {n} of {all}", n=len(t.started), all=max(t.rounds_planned, len(t.started)))
    return _picture(t.name, about, headline, [(s.rank, s.player.name, ranked(s.points, ranking)) for s in board], t.club)
