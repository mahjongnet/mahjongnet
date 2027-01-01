"""What people share of a game: a picture of its results, which static/share.js draws, and texts to paste into WhatsApp."""

from __future__ import annotations

from urllib.parse import urlsplit

from .. import casual, nights, timetable, tournaments, urls, zones
from ..config import settings
from ..lang import many, tr
from ..models import CasualGame, GameNight, Round, Tournament
from .deps import WINDS, day, ranked, standing, weekday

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
    about = [tr("Casual play") if game.club else "", f"{day(zones.local(game.ended_at).date().isoformat())} · {tr(tournaments.RULESETS[game.ruleset])} · {many('{n} hand', '{n} hands', hands)}"]
    return _picture(game.club.title if game.club else tr("Casual play"), about, tr("Final scores"),
                    [(s.rank, s.player.label, standing(s.points, game)) for s in casual.totals(game) if s.hands], game.club)


def of_tournament(t: Tournament, board) -> dict | None:
    """Between rounds and at the end, as everything can still change while one is played."""
    if not t.started or t.open_round:
        return None
    ranking = t.ranking["ranking"]
    about = [t.club.title, " · ".join(filter(None, [day(t.date), t.place, tr(tournaments.RULESETS[t.ruleset])]))]
    headline = tr("Final results") if t.finished_at else tr("After this: {what}", what=tournaments.round_name(0, t.started[-1].stage)) if t.started[-1].stage else tr("After round {n} of {all}", n=len(t.started), all=max(t.all_rounds, len(t.started)))
    return _picture(t.name, about, headline, [(s.rank, s.player.name, ranked(s.points, ranking)) for s in board], t.club)


# ---- texts for WhatsApp ---------------------------------------------------------------------------

LINES = 30
MEDALS = {1: "🥇", 2: "🥈", 3: "🥉"}


def bold(text: str) -> str:
    return f"*{text.replace('*', '')}*"


def _text(*parts: list[str]) -> str:
    """Parts of lines, with an empty line between them."""
    return "\n\n".join("\n".join(filter(None, part)) for part in parts if any(part))


def _places(rows: list[tuple[int, str, str]]) -> list[str]:
    left = len(rows) - LINES
    lines = [f"{MEDALS.get(rank, f'{rank}.')} {name}: {points}" for rank, name, points in (rows[:LINES] if left > 0 else rows)]
    return [*lines, tr("and {n} more", n=left) if left > 0 else ""]


def game_text(game: CasualGame) -> str:
    what = of_game(game)
    return _text([bold(what["title"]), *what["about"], f"📍 {game.venue.spot}" if game.venue else ""], _places([(s.rank, s.player.label, standing(s.points, game)) for s in casual.totals(game) if s.hands]),
                 [urls.casual(game.code)]) if what else ""


def round_text(r: Round) -> str:
    """Who sits where, or after the round what everyone got there."""
    t = r.tournament
    if not r.started_at:
        return ""
    tables = [[bold(tr("Table {n}", n=seats[0].table) + (f" · {tr('Second chance')}" if 0 < r.main_tables < seats[0].table else "")),
               *(f"{seat.entry.name}: {standing(seat.points, t)}" if r.closed_at else f"{tr(WINDS[seat.seat])}: {seat.entry.name}" for seat in seats)] for seats in r.tables]
    return _text([bold(f"{t.name} · {tournaments.round_name(r.number, r.stage)}")], *tables, [(tr("Go on without playing: {names}", names=names) if r.main_tables and r.number == 1 else tr("Sitting out: {names}", names=names)) if (names := ", ".join(s.entry.name for s in r.sitting_out)) else ""],
                 [f"{tr('Scores')}: {settings.base_url}{t.path}/round/{r.number}"])


def tournament_text(t: Tournament, board) -> str:
    """An invitation, and later the results. While a round is played there's nothing to say here, but the round has its own."""
    link = f"{settings.base_url}{t.path}"
    if t.started:
        what = of_tournament(t, board)
        ranking = t.ranking["ranking"]
        return _text([bold(t.name), what["headline"]], _places([(s.rank, s.player.name, ranked(s.points, ranking)) for s in board]),
                     [bold(tr("Second chance")), *_places([(s.rank, s.player.name, ranked(s.points, ranking)) for s in second])] if (second := tournaments.second_board(t)) else [], [link]) if what else ""
    playing = sum(e.kind == "player" for e in t.entries)
    table = timetable.of(t)
    return _text([bold(t.name), t.club.title],
                 [f"📅 {day(t.date)}{f', {t.time}' if t.time else ''}", f"📍 {t.place}" if t.place else "",
                  f"🀄 {tr(tournaments.RULESETS[t.ruleset])} · {tr(tournaments.CHOICES['finals'][t.finals]) if t.knockout else ' + '.join([many('{n} round', '{n} rounds', t.rounds_planned), *(tr(tournaments.STAGES[s]) for s in t.last_stages)])}", f"💰 {tr('Entry fee: {fee}', fee=t.fee)}" if t.fee else "",
                  f"👥 {tr('Places left: {n} of {all}.', n=max(0, t.places - playing), all=t.places)}" if t.places else ""],
                 [f"{timetable.shown(row.start)} {title(row)}" for row in table.rows] if table else [],
                 [f"{tr('Sign up to play') if tournaments.signup_open(t) else tr('Follow it here')}: {link}"])


def title(row: timetable.Row) -> str:
    return {"round": tournaments.round_name(row.number, row.stage), "lunch": tr("Long break"), "closing": tr("Award ceremony")}[row.kind]


def night_text(night: GameNight) -> str:
    time = f", {night.time}{f'–{night.until}' if night.until else ''}" if night.time else ""
    return _text([bold(night.title), nights.hosts(night)], [f"📅 {weekday(night.date)}, {day(night.date)}{time}", f"📍 {night.place}" if night.place else ""],
                 [f"{tr('Say if you are coming')}: {settings.base_url}{night.path}"])
