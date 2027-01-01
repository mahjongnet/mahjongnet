"""Tournaments: their rules, their players, and the seating of each round."""

from __future__ import annotations

import re
import threading
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import date, timedelta
from random import Random, random

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import changelog, push, seating, venues, zones
from . import accounts
from .accounts import clean_line, clean_text
from .errors import ServiceError
from .lang import day, later, tr
from .models import AdminNote, Club, Entry, GameTable, KeyValue, RemoteActor, Round, Seat, Tournament, User, utcnow
from .scoring import mcr, orama, riichi, standings, variants, zung_jung

MAIN = {"zung-jung": "Zung Jung", "mcr": "MCR", "riichi": "Riichi", "orama-108": "ORAMA 108"}
RULESETS = MAIN | variants.NAMES                                    # the others are only for casual games, and have no tools
RULES = {"zung-jung": zung_jung, "mcr": mcr, "riichi": riichi, "orama-108": orama} | variants.GAMES
KINDS = {"player": later("Playing"), "substitute": later("Substitute"), "waiting": later("Waiting list"), "withdrawn": later("Withdrawn")}
SEATINGS = {"random": later("New opponents"), "score": later("By score"), "ladder": later("Ladder"), "balanced": later("Balanced")}
# The same with a few words on each, for when a round is drawn.
DRAWS = {"random": later("New opponents: as few as possible meet again"), "score": later("By score: the best play each other"),
         "ladder": later("Ladder: winners move up a table"), "balanced": later("Balanced: every level at each table")}

# What organizers choose between, the default first.
CHOICES = {
    "ruleset": MAIN,
    "signup": {"closed": later("The organizers add everyone"), "accounts": later("People with an account can sign up"),
               "anyone": later("Anyone can sign up")},
    "elsewhere": {"no": later("No"), "yes": later("Yes")},           # whether people from other servers can sign up as well
    "seating": SEATINGS,
    "finals": {"none": later("Everyone plays every round"), "final": later("Rounds, then a final for the best 4"), "semifinal": later("Rounds, then a semifinal for the best 8"),
               "best16": later("Rounds, then a knockout for the best 16"), "best32": later("Rounds, then a knockout for the best 32"),
               "knockout": later("Knockout from the first round"), "orama": later("ORAMA knockout")},
    "second_chance": {"yes": later("Yes"), "no": later("No")},       # whether those who are out of a knockout go on playing
    "carry": {"zero": later("Nothing: everyone starts from zero"), "half": later("Half of them"), "all": later("All of them")},
    "score_entry": {"table": later("One player at each table"), "officials": later("Only referees and organizers")},
    "ranking": {"square-root": later("Square-root match points"), "table-points": later("Match points for places at the table"),
                "uma": later("Points with a bonus for places at the table"), "raw": later("Raw points")},
    "ties": {"raw-total": later("Total raw points, then a shared rank"), "wins": later("Hands won, then the fewest winning tiles discarded"),
             "shared": later("A shared rank straight away")},
    "penalties": {"raw": later("Raw points"), "match": later("Match points")},
    "minimum": {"0": later("None"), "5": later("5 points")},
    "uma": {"15-5": later("15,000 and 5,000"), "10-5": later("10,000 and 5,000"), "20-10": later("20,000 and 10,000"),
            "30-10": later("30,000 and 10,000"), "none": later("None")},
    "oka": {"none": later("None"), "20": later("20,000 for the first")},
    "red_fives": {"no": later("None"), "yes": later("Three: one 5 of each suit")},
    "listed_limit": {"full": later("Pay their full value"), "capped": later("Cap at 320")},
    "flowers": {"no": later("Without flowers"), "yes": later("With the eight flowers")},
}
STAGES = {"best32": later("Best 32"), "best16": later("Best 16"), "semifinal": later("Semifinal"), "final": later("Final")}
KNOCKOUTS = ("knockout", "orama")
STAGE_SIZE = {"best32": 32, "best16": 16, "semifinal": 8, "final": 4}
CARRY = {"zero": 0, "half": .5, "all": 1}
# Which of them each ruleset has, its default first. Where there's only one, it isn't shown.
OFFERED = {
    "zung-jung": {"ranking": ("square-root", "raw"), "ties": ("raw-total", "shared"), "penalties": ("raw", "match"), "minimum": ("0", "5"),
                  "listed_limit": ("full", "capped"), "uma": (), "oka": (), "red_fives": ()},
    "mcr": {"ranking": ("table-points", "raw"), "ties": ("raw-total", "shared"), "penalties": ("raw", "match"), "minimum": (), "listed_limit": (),
            "uma": (), "oka": (), "red_fives": ()},
    "riichi": {"ranking": ("uma",), "ties": ("shared",), "penalties": ("match",), "minimum": (), "listed_limit": (),
               "uma": tuple(riichi.UMA), "oka": tuple(riichi.OKA), "red_fives": riichi.RED_FIVES},
    "orama-108": {"ranking": ("raw",), "ties": ("wins", "shared"), "penalties": ("raw",), "minimum": ("0", "5"), "listed_limit": (),
                  "uma": (), "oka": (), "red_fives": ()},
}
OFFERED = {key: {**offered, "flowers": ()} for key, offered in OFFERED.items()}
OFFERED |= {key: {**dict.fromkeys(OFFERED["riichi"], ()), "flowers": ("no", "yes") if key == "hong-kong" else ()} for key in variants.GAMES}
NUMBERS = {"rounds_planned": (1, 50), "hands": (1, 64), "minutes": (5, 600), "places": (4, 400), "final_hands": (1, 64), "final_minutes": (0, 600)}
USUAL = {"zung-jung": {"hands": "8", "minutes": "60"}, "mcr": {"hands": "16", "minutes": "120"}, "riichi": {"hands": "8", "minutes": "90"},
         "orama-108": {"hands": "8", "minutes": ""}}                 # what a form starts with when a ruleset is chosen
OPTIONAL = ("minutes", "places", "final_hands", "final_minutes")
DEFAULTS = {"rounds_planned": "4", "hands": "8", "minutes": "60", "places": "", "fee": "", "final_hands": "", "final_minutes": ""} | {key: next(iter(options)) for key, options in CHOICES.items()}
MOST_PLAYERS = 400
CLOCK_STEP = 5                                                      # minutes that a button adds to a round's clock, or takes off it


# ---- the rules ------------------------------------------------------------------------------------


def _offered(values: Mapping[str, str]) -> dict[str, str]:
    """With the ruleset's default for whatever it doesn't have."""
    offered = OFFERED.get(values.get("ruleset", DEFAULTS["ruleset"]), {})
    return {**values, **{key: next(iter(options), DEFAULTS[key]) for key, options in offered.items() if values.get(key) not in options}}


def values_of(t: Tournament) -> dict[str, str]:
    """What a tournament's form shows."""
    return {"name": t.name, "date": t.date, "time": t.time, "venue": str(t.venue_id or ""), "place": "" if t.venue_id else t.place, "about": t.about, "fee": t.fee, "signup": t.signup, "elsewhere": t.elsewhere, "places": str(t.places or ""), "rounds_planned": str(t.rounds_planned), "hands": str(t.hands),
            "minutes": str(t.minutes or ""), "final_hands": str(t.final_hands or ""), "final_minutes": "" if t.final_minutes is None else str(t.final_minutes), "ruleset": t.ruleset, "minimum": DEFAULTS["minimum"], "listed_limit": DEFAULTS["listed_limit"], "uma": DEFAULTS["uma"], "oka": DEFAULTS["oka"], "red_fives": DEFAULTS["red_fives"], "seating": t.seating, "score_entry": t.score_entry, "finals": t.finals, "carry": t.carry, "second_chance": t.second_chance,
            **{key: str(value) for key, value in {**t.ranking, **t.scoring}.items() if key in CHOICES}}


def new_values(club: Club) -> dict[str, str]:
    known = {key: value for key, value in (club.preset or {}).items() if key in DEFAULTS and (key not in CHOICES or value in CHOICES[key])}
    return _offered({"name": "", "date": zones.today().isoformat(), "time": "", "venue": "", "place": "", "about": "", **DEFAULTS, **known})


def copied_values(t: Tournament) -> dict[str, str]:
    """For another one like it: on the same day of the week, the first that's after both it and today."""
    day = date.fromisoformat(t.date)
    weeks = max(0, (date.today() - day).days // 7) + 1
    return {**_offered(values_of(t)), "date": (day + timedelta(weeks=weeks)).isoformat(), "copy": str(t.id), "players": "1"}


def read_choices(values: Mapping[str, str], casual: bool = False) -> dict[str, str]:
    """`casual`: for a casual game, which can have any ruleset."""
    chosen = {key: values.get(key, DEFAULTS[key]) for key in CHOICES}
    if any(chosen[key] not in options for key, options in (CHOICES | ({"ruleset": RULESETS} if casual else {})).items()):
        raise ServiceError(tr("That can't be done."))
    return _offered(chosen)


def scoring_of(chosen: Mapping[str, str], casual: bool = False) -> dict:
    """The ruleset's options."""
    if chosen["ruleset"] in variants.GAMES:
        return asdict(variants.Flowers(chosen["flowers"]) if chosen["ruleset"] == "hong-kong" else variants.Options())
    return asdict({
        "zung-jung": lambda: zung_jung.Options(int(chosen["minimum"]), chosen["listed_limit"]),
        "mcr": mcr.Options,
        "riichi": lambda: riichi.Options("mangan" if casual else "score", chosen["uma"], chosen["oka"], chosen["red_fives"]),
        "orama-108": lambda: orama.Options(int(chosen["minimum"])),
    }[chosen["ruleset"]]())


def _read(db: Session, values: Mapping[str, str]) -> dict:
    """A form's values as they're kept."""
    name = clean_line(values.get("name", ""), 100)
    if not name:
        raise ServiceError(tr("The tournament needs a name."))
    try:
        day = date.fromisoformat(values.get("date", ""))
        if not 1900 <= day.year <= 2200:
            raise ValueError
    except ValueError:
        raise ServiceError(tr("Pick a date for the tournament.")) from None
    time = values.get("time", "").strip()[:5]                        # some browsers add seconds
    if time and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", time):
        raise ServiceError(tr("Write the time like this: 19:00."))
    labels = {"rounds_planned": tr("Rounds"), "hands": tr("Hands in each round"), "minutes": tr("Minutes for each round"),
              "places": tr("Places"), "final_hands": tr("Hands after the cutoff"), "final_minutes": tr("Minutes after the cutoff")}
    numbers = {}
    for key, (least, most) in NUMBERS.items():
        text = values.get(key, "").strip()
        if key in OPTIONAL and not text:
            numbers[key] = None
            continue
        if not re.fullmatch(r"[0-9]{1,4}", text) or not least <= int(text) <= most:
            raise ServiceError(tr("{what}: from {least} to {most}.", what=labels[key], least=least, most=most))
        numbers[key] = int(text)
    chosen = read_choices(values)
    return {
        "name": name, "date": day.isoformat(), "time": time, "about": clean_text(values.get("about", "")), "signup": chosen["signup"], "elsewhere": chosen["elsewhere"], **venues.chosen(db, values), **numbers,
        "fee": clean_line(values.get("fee", ""), 40), "seating": chosen["seating"], "finals": chosen["finals"], "carry": chosen["carry"], "second_chance": chosen["second_chance"], "score_entry": chosen["score_entry"],
        "ranking": asdict(standings.Options(chosen["ranking"], chosen["ties"], chosen["penalties"])),
        "ruleset": chosen["ruleset"],
        "scoring": scoring_of(chosen),
    }


def create(db: Session, club: Club, user: User, values: Mapping[str, str], keep: bool = False, players_of: Tournament | None = None) -> Tournament:
    """`keep`: the club's next tournaments start with these rules. `players_of`: the same people play."""
    came = [e for e in players_of.entries if e.kind in ("player", "substitute")] if players_of else []
    read, last = _read(db, values), db.get(KeyValue, LAST)
    # SQLite would use a deleted tournament's number again, and old links would lead here.
    number = max(int(last.value), db.scalar(select(func.max(Tournament.id))) or 0) + 1 if last else None
    t = Tournament(id=number, club=club, created_by_id=user.id, **read)
    t.entries = [Entry(number=n, name=e.name, kind=e.kind, user_id=e.user_id, actor_id=e.actor_id) for n, e in enumerate(came, 1)]
    db.add(t)
    db.flush()
    if keep:
        _keep(t)
    db.commit()
    return t


LAST = "last-deleted-tournament"                                     # the highest number of one that's gone


# What the change log says about the settings. The others, such as the description, don't matter for the results.
LOGGED = ("name", "date", "time", "place", "rounds_planned", "finals", "carry", "second_chance", "hands", "minutes", "final_hands", "final_minutes", "score_entry")


def change(db: Session, t: Tournament, who: str, values: Mapping[str, str], keep: bool = False) -> bool:
    """Whether a draft was lost."""
    new = _read(db, {**values_of(t), **values} if t.started else values)
    if t.started:
        new = {key: value for key, value in new.items() if key not in ("ruleset", "ranking", "scoring")}
    other, lost = t.finals != new["finals"] and (t.knockout or new["finals"] in KNOCKOUTS), False
    if other and t.started:
        raise ServiceError(tr("The first round has started, so it's too late to change to or from a knockout, or to another kind."))
    if other:                                                        # the first round is drawn in another way
        lost = _players_changed(t)
    drawn = [r for r in t.rounds if not r.stage] if new["finals"] not in KNOCKOUTS else t.rounds
    if len(drawn) < len(t.rounds) and any(new[key] != getattr(t, key) for key in ("rounds_planned", "finals", "carry")):
        raise ServiceError(tr("The best players have been drawn already, so the rounds and the final can't change any more."))
    if new["rounds_planned"] < len(drawn) and new["finals"] not in KNOCKOUTS:
        raise ServiceError(tr("Round {n} has been drawn already, so there can't be fewer rounds than that.", n=len(drawn)))
    if t.started and (changed := {key: [getattr(t, key), new[key]] for key in LOGGED if getattr(t, key) != new[key]}):
        changelog.note(t, who, "settings", **changed)
    moved = any(new.get(key, getattr(t, key)) != getattr(t, key) for key in ("date", "time", "place"))
    for key, value in new.items():
        setattr(t, key, value)
    _fill(t)
    if keep:
        _keep(t)
    if moved:
        for entry in t.entries:
            entry.reminded_at = None
    _saved(db, t)
    if moved and not t.finished_at:
        push.tell(db, [e.user_id for e in t.entries if e.kind in ("player", "waiting")], "event",
                  lambda: (t.name, " · ".join(filter(None, [tr("The time or the place has changed"), day(t.date), t.time, t.place]))), t.path)
    return lost


def _keep(t: Tournament) -> None:
    t.club.preset = {key: value for key, value in values_of(t).items() if key in DEFAULTS}


def delete(db: Session, t: Tournament, user: User, sure: bool = False, name: str = "") -> None:
    """`name`: what they typed, which has to be the tournament's name once there can be scores."""
    if t.started and " ".join(name.split()).casefold() != " ".join(t.name.split()).casefold():
        raise ServiceError(tr("Type the tournament's name exactly to delete it."))
    if not t.started and not sure:
        raise ServiceError(tr("Tick the box to delete the tournament."))
    if t.started or user.powers:
        db.add(AdminNote(who=f"@{user.username}", what="deleted-tournament", about=f"{t.name}, {t.club.title}", data={}))
    last = db.get(KeyValue, LAST)
    if last is None:
        db.add(KeyValue(key=LAST, value=str(t.id)))
    elif t.id > int(last.value):
        last.value = str(t.id)
    people, title, path = [] if t.started or t.finished_at or t.date < date.today().isoformat() else [e.user_id for e in t.entries if e.kind != "withdrawn"], t.name, t.club.path
    t.rounds.clear()
    db.flush()
    db.delete(t)
    db.commit()
    push.tell(db, people, "event", lambda: (title, tr("This is cancelled.")), path, but=user.id, tag=title)


# ---- players --------------------------------------------------------------------------------------


def _players_changed(t: Tournament) -> bool:
    """A round that's being prepared has to be drawn again. Whether there was one."""
    if t.draft is None:
        return False
    t.rounds.remove(t.draft)
    return True


def _fill(t: Tournament, here: bool = False) -> None:
    """Whoever has waited longest gets a place that's free, until the first round is drawn. `here`: only those who have checked in."""
    if t.rounds:
        return
    free = (t.places or MOST_PLAYERS) - sum(e.kind == "player" for e in t.entries)
    for entry in [e for e in t.entries if e.kind == "waiting" and (e.came_at or not here)][:max(0, free)]:
        entry.kind = "player"
        if entry.id and entry.user_id:                               # they didn't sign up just now
            t.got_places = [*getattr(t, "got_places", []), entry.user_id]


def _saved(db: Session, t: Tournament) -> None:
    """Saves it, and tells those whom _fill gave a place."""
    people, t.got_places = getattr(t, "got_places", []), []
    db.commit()
    push.tell(db, people, "event", lambda: (t.name, tr("You were on the waiting list, and now you have a place.")), t.path)


_list = threading.Lock()


@contextmanager
def alone(db: Session) -> Iterator[None]:
    """One change to a list of players at a time, as many people may sign up at once. Everything is read again."""
    with _list:
        db.rollback()
        try:
            yield
        finally:
            db.rollback()                                            # does nothing after a commit


def signup_open(t: Tournament) -> bool:
    return t.signup != "closed" and not t.rounds and not t.finished_at and t.date >= (date.today() - timedelta(days=1)).isoformat()


def entry_of(t: Tournament, user: User | None) -> Entry | None:
    return next((e for e in t.entries if user and e.user_id == user.id), None)


def sign_up(db: Session, t: Tournament, user: User | None, name: str) -> Entry:
    """Someone puts themselves on the list."""
    with alone(db):
        if not signup_open(t):
            raise ServiceError(tr("Sign-up for this tournament is closed. Ask the organizers."), 403)
        if t.signup == "accounts" and user is None:
            raise ServiceError(tr("Log in to sign up for this tournament."), 403)
        if user and user.bot:
            raise ServiceError(tr("Bots can't play in tournaments."), 403)
        name = clean_line(name, 60)
        if not name:
            raise ServiceError(tr("Write your name."))
        if entry_of(t, user):
            raise ServiceError(tr("You're on the list already."), 409)
        if any(e.name.casefold() == name.casefold() for e in t.entries):
            raise ServiceError(tr("{name} is on the list already. If that's somebody else, add an initial to your name.", name=name), 409)
        if len(t.entries) >= MOST_PLAYERS:
            raise ServiceError(tr("A tournament can have {n} players at most.", n=MOST_PLAYERS))
        entry = Entry(number=max((e.number for e in t.entries), default=0) + 1, name=name, user_id=user.id if user else None, kind="waiting")
        t.entries.append(entry)
        _fill(t)
        _saved(db, t)
        return entry


def sign_up_from(db: Session, t: Tournament, actor: RemoteActor) -> Entry:
    """Somebody with an account on another server does, which has said so."""
    with alone(db):
        if entry := next((e for e in t.entries if e.actor_id == actor.id), None):
            return entry
        if t.elsewhere != "yes" or not signup_open(t) or len(t.entries) >= MOST_PLAYERS:
            raise ServiceError(tr("Sign-up for this tournament is closed. Ask the organizers."), 403)
        taken, name = {e.name.casefold() for e in t.entries}, clean_line(actor.title, 60)
        for name in (name, f"{name[:30]} ({actor.address})"[:120], f"{name[:30]} ({actor.id})"):
            if name.casefold() not in taken:
                break
        entry = Entry(number=max((e.number for e in t.entries), default=0) + 1, name=name, actor_id=actor.id, kind="waiting")
        t.entries.append(entry)
        _fill(t)
        _saved(db, t)
        return entry


def cancel_from(db: Session, t: Tournament, actor: RemoteActor) -> None:
    """The same, but they can't come after all. Once tables are drawn, that's between them and the organizers."""
    with alone(db):
        entry = next((e for e in t.entries if e.actor_id == actor.id), None)
        if entry and not t.rounds:
            t.entries.remove(entry)
            _fill(t)
            _saved(db, t)


def cancel(db: Session, t: Tournament, user: User) -> None:
    """Someone takes themselves off the list again."""
    with alone(db):
        entry = entry_of(t, user)
        if entry is None:
            raise ServiceError(tr("You aren't on the list."), 409)
        if t.rounds:
            raise ServiceError(tr("The tables have been drawn already. Tell the organizers that you can't come."), 409)
        t.entries.remove(entry)
        _fill(t)
        _saved(db, t)


def leave(db: Session, t: Tournament, user: User) -> None:
    """Somebody takes their account out of a tournament that has started. Their name and results stay, as a guest's."""
    with alone(db):
        entry = entry_of(t, user)
        if entry is None or not t.started:
            raise ServiceError(tr("That can't be done."), 409)
        entry.user = None
        changelog.forget(t, user)
        db.commit()


def add_players(db: Session, t: Tournament, who: str, text: str) -> tuple[int, list[str], bool]:
    """One on each line, numbered or not. @name is somebody with an account here. How many there were, which names are now there twice, and whether a draft was lost."""
    names = [clean_line(re.sub(r"^\s*(?:\d+\s*[.)]|[-*•])\s*", "", line), 60) for line in text[:100_000].splitlines()]
    names = [name for name in names if name]
    if not names:
        raise ServiceError(tr("Write at least one name."))
    with alone(db):
        people = [accounts.find(db, name) if name.startswith("@") else None for name in names]
        if unknown := [name for name, user in zip(names, people) if name.startswith("@") and user is None]:
            raise ServiceError(tr("There's no account called {name} on this server. For a guest, leave out the @.", name=", ".join(unknown[:10])))
        if any(user and user.bot for user in people):
            raise ServiceError(tr("Bots can't play in tournaments."))
        there = {e.user_id for e in t.entries} | {n for n, times in Counter(user.id for user in people if user).items() if times > 1}
        if again := {f"@{user.username}": 1 for user in people if user and user.id in there}:
            raise ServiceError(tr("These would be on the list twice: {names}", names=", ".join(list(again)[:10])))
        names = [user.label[:60] if user else name for name, user in zip(names, people)]
        if len(t.entries) + len(names) > MOST_PLAYERS:
            raise ServiceError(tr("A tournament can have {n} players at most.", n=MOST_PLAYERS))
        number = max((e.number for e in t.entries), default=0)
        for name, user in zip(names, people):
            number += 1
            t.entries.append(Entry(number=number, name=name, user_id=user.id if user else None))
        if t.started:
            changelog.note(t, who, "joined", names=names)
        lost = _players_changed(t)
        db.commit()
    counts = Counter(e.name.casefold() for e in t.entries)
    twice = {name.casefold(): name for name in names if counts[name.casefold()] > 1}
    return len(names), list(twice.values()), lost


def rename(db: Session, entry: Entry, who: str, name: str) -> None:
    name = clean_line(name, 60)
    if not name:
        raise ServiceError(tr("Write at least one name."))
    if entry.tournament.started and entry.name != name:
        changelog.note(entry.tournament, who, "renamed", before=entry.name, after=name)
    entry.name = name
    db.commit()


def set_kind(db: Session, entry: Entry, who: str, kind: str) -> bool:
    """Whether a draft was lost."""
    if kind not in KINDS:
        raise ServiceError(tr("That can't be done."))
    lost = kind != entry.kind and _players_changed(entry.tournament)
    if entry.tournament.started and entry.kind != kind:
        changelog.note(entry.tournament, who, "kind", name=entry.name, before=entry.kind, after=kind)
    entry.kind = kind
    if kind != "waiting":
        _fill(entry.tournament)
    _saved(db, entry.tournament)
    return lost


def remove(db: Session, entry: Entry, who: str) -> bool:
    """Whether a draft was lost."""
    t = entry.tournament
    if any(seat.round.started_at for seat in entry.seats) or any(p.entry_id == entry.id for r in t.rounds for p in r.penalties):
        raise ServiceError(tr("{name} has been seated already. Mark them as withdrawn instead.", name=entry.name))
    if t.started:
        changelog.note(t, who, "left", name=entry.name)
    lost = _players_changed(t)
    db.flush()
    db.expire(entry, ["seats"])
    t.entries.remove(entry)
    _fill(t)
    _saved(db, t)
    return lost


def absent(t: Tournament) -> list[Entry]:
    """Who would be drawn for the first round, but hasn't checked in. Nobody if check-in wasn't used."""
    if t.started or not any(e.came_at for e in t.entries):
        return []
    return [e for e in t.entries if e.kind in ("player", "substitute") and not e.came_at]


def leave_out(db: Session, t: Tournament) -> tuple[int, bool]:
    """Whoever isn't there for the first round is withdrawn, and people who are there get their places from the waiting list. How many, and whether a draft was lost."""
    with alone(db):
        gone = absent(t)
        if not gone:
            raise ServiceError(tr("Everyone who's playing has checked in."), 409)
        lost = _players_changed(t)
        for entry in gone:
            entry.kind = "withdrawn"
        _fill(t, here=True)
        _saved(db, t)
    return len(gone), lost


# ---- rounds ---------------------------------------------------------------------------------------


def _seating(r: Round) -> seating.Seating:
    return seating.Seating([tuple(seat.entry_id for seat in table) for table in r.tables], [seat.entry_id for seat in r.sitting_out])


def _chombos(table: GameTable) -> list[int]:
    """Whoever made one, as often as they did."""
    seats = {seat.seat: seat.entry_id for seat in table.seats}
    return [seats[hand.result["chombo"]] for hand in table.hands if "chombo" in hand.result]


def round_name(number: int, stage: str = "") -> str:
    return tr(STAGES[stage]) if stage else tr("Round {n}", n=number)


def _games(r: Round, part: str) -> list[GameTable]:
    """`part`: "main" for the tables of a knockout, "side" for those of the second chance, or empty for all."""
    return [table for table in r.game_tables if not part or (table.number > r.main_tables) == (part == "side")]


def _wins(rounds: Iterable[Round], part: str = "") -> dict[int, tuple[int, int]]:
    """How many hands each entry won, and how many others won on their tiles."""
    won, given = Counter(), Counter()
    for r in rounds:
        for table in _games(r, part):
            seats = {seat.seat: seat.entry_id for seat in table.seats}
            for hand in table.hands:
                if hand.result["winner"] is not None:
                    won[seats[hand.result["winner"]]] += 1
                    if hand.result["discarder"] is not None:
                        given[seats[hand.result["discarder"]]] += 1
    return {entry: (won[entry], given[entry]) for entry in {*won, *given}}


def _finishes(t: Tournament) -> list[list[list[int]]]:
    """For the ladder: each round's tables, with whoever did best at a table first. Between equals the leaderboard decides, and then chance."""
    ranks, found = {s.player.id: s.rank for s in leaderboard(t)}, []
    for r in t.started:
        points = Counter()
        for table in r.game_tables:
            points.update(table_points(table))
        for p in r.penalties:
            if not p.removed_by and p.off == "raw":
                points[p.entry_id] -= p.points
            elif not p.removed_by and p.off == "others":
                points.update({entry.id: p.points for entry in others(r, p.entry_id)})
        found.append([sorted((seat.entry_id for seat in table), key=lambda n: (-points[n], ranks.get(n, len(ranks) + 1), random())) for table in r.tables])
    return found


def _ranks(t: Tournament, how: str, players: list[int]) -> dict | None:
    """What a round is drawn by. In the first round everyone is equal, so it's chance."""
    if how == "random":
        return None
    if how == "ladder":
        places = seating.ladder(_finishes(t))
        return {n: places.get(n, (len(players), 0)) for n in players}    # newcomers start at the bottom
    return {s.player.id: s.rank for s in leaderboard(t)}


def table_points(table: GameTable) -> dict[int, int]:
    """What each entry at a table has. Once it's over, the riichi bets that nobody won go to whoever is first."""
    points = {seat.entry_id: seat.points for seat in table.seats if seat.points is not None}
    return riichi.collect(points, table.states[-1]) if points and table.round.tournament.ruleset == "riichi" and (table.done or table.round.closed_at) else points


def others(r: Round, entry_id: int) -> list[Entry]:
    """Who else is at somebody's table in a round. Nobody if they sit out."""
    return next(([seat.entry for seat in table if seat.entry_id != entry_id] for table in r.tables if any(seat.entry_id == entry_id for seat in table)), [])


def podium(t: Tournament, board: list[standings.Standing]) -> list[tuple[int, list[standings.Standing]]]:
    """For the award ceremony: who shares third, second and first place, in that order. Only once every round is over."""
    if not t.started or t.open_round or not t.finished_at and len(t.started) < t.all_rounds:
        return []
    places = ((rank, [s for s in board if s.rank == rank]) for rank in (3, 2, 1))
    return [(rank, who) for rank, who in places if who]


def leaderboard(t: Tournament) -> list[standings.Standing]:
    """Everyone's place so far, with entries as players. Substitutes and people who are waiting aren't ranked. While a round is open it's provisional.

    Whoever plays in the semifinal or the final is before everyone who doesn't. What they have there is what they took with them, and what they got in it.
    In a knockout whoever got further is higher, and points are from the last round of it that they played. The second chance doesn't count here.
    """
    if t.knockout:
        return _knockout_board(t, t.started, through(t)[0] if _undecided(t) else ())
    board = totals(t, [r for r in t.started if not r.stage])
    for r in t.started:
        if r.stage:
            board = _after_stage(t, board, r)
    return board


def _after_stage(t: Tournament, before: list[standings.Standing], r: Round) -> list[standings.Standing]:
    """Between equals, whoever was placed higher before goes first."""
    inside, share, own = {seat.entry_id for table in r.tables for seat in table}, CARRY[t.carry], {s.player.id: s for s in totals(t, [r])}
    found = []
    for s in before:
        there, rounds = own[s.player.id], s.rounds + own[s.player.id].rounds
        if s.player.id in inside:
            points = round(share * s.points + there.points, 9)
            found.append(((0, -points, s.rank), replace(s, points=points, raw=round(share * s.raw + there.raw), rounds=rounds)))
        else:
            found.append(((1, 0, s.rank), replace(s, rounds=rounds)))
    return _ranked(found)


def _knockout_board(t: Tournament, rounds: Sequence[Round], on: Sequence[int] = ()) -> list[standings.Standing]:
    """`on`: who goes on from the last of these rounds, the best first. They're above the others, even if some of those have more points."""
    board, goes = totals(t, []), {n: i for i, n in enumerate(on)}
    for r in rounds:
        own, inside = {s.player.id: s for s in totals(t, [r], "main")}, {seat.entry_id for seat in r.main}
        found = []
        for s in board:
            n, there = s.player.id, own[s.player.id]
            if n in inside:
                ahead = r is rounds[-1] and n in goes
                found.append(((0, not ahead, goes[n] if ahead else 0, there.rank, s.rank), replace(there, rounds=s.rounds + there.rounds)))
            else:
                found.append(((1, 0, 0, 0, s.rank), replace(s, rounds=s.rounds + (None,))))
        board = _ranked(found)
    return board


def _undecided(t: Tournament) -> bool:
    """Whether somebody goes on from the last round of a knockout, and there are scores to tell who."""
    return bool(t.knockout and t.started and t.started[-1].stage != "final" and any(seat.points is not None for seat in t.started[-1].main))


def through(t: Tournament) -> tuple[list[int], bool]:
    """Who goes on in a knockout after the last round, the best first, and whether chance had to decide between equals.

    Those are the best two of each table (or only the best: see winners_only) and whoever had no opponents, and then the best of the others. If somebody left,
    the next one takes their place.
    """
    r = t.started[-1]
    own, was = {s.player.id: s.rank for s in totals(t, [r], "main")}, {s.player.id: s.rank for s in _knockout_board(t, t.started[:-1])}
    playing = {e.id for e in t.entries if e.kind == "player"}

    def worth(n: int) -> tuple[int, int]:
        return own[n], was[n]

    def lot(n: int) -> float:                                        # the same each time somebody looks
        return Random(f"{r.id}-{n}").random()

    tables = [sorted((seat.entry_id for seat in table if seat.entry_id in playing), key=lambda n: (*worth(n), lot(n))) for table in r.tables[:r.main_tables]]
    alone = t.winners_only(r.number)
    at = {n: (table, min(place, 1) if alone else place) for table, players in enumerate(tables) for place, n in enumerate(players)}
    free = [seat.entry_id for seat in r.main if not seat.table and seat.entry_id in playing]
    order = sorted(at, key=lambda n: (at[n][1], *worth(n), lot(n)))
    size = min(seating.knockout(len(r.main), alone)[1], (len(order) + len(free)) // 4 * 4)
    on, out = order[:max(0, size - len(free))], order[max(0, size - len(free)):]
    even = any(worth(a) == worth(b) and (at[a][0] == at[b][0] or at[a][1] == at[b][1]) for a in on for b in out)
    return (on + free)[:size], even


def goes_on(t: Tournament, number: int) -> str:
    """Who goes on from a round of a knockout, in words."""
    if t.winners_only(number):
        return tr("The best at each table goes on, and then the best of all others, until there are {n} players.", n=t.bracket[1] if len(t.bracket) > 1 else 4)
    return tr("The best two at each table go on, and then the best of the others until all tables are full.")


def second_board(t: Tournament) -> list[standings.Standing]:
    """The places in the second chance: everyone who has played in it, with only their points from there."""
    if not t.knockout:
        return []
    return _ranked([((s.rank,), s) for s in totals(t, t.started, "side") if any(points is not None for points in s.rounds)])


def _ranked(found: list[tuple[tuple, standings.Standing]]) -> list[standings.Standing]:
    """In the order of their keys. Those with the same one share a rank."""
    found = sorted(found, key=lambda one: one[0])
    board: list[standings.Standing] = []
    for i, (key, s) in enumerate(found):
        board.append(replace(s, rank=board[-1].rank if i and key == found[i - 1][0] else i + 1))
    return board


def cut(t: Tournament, board: Sequence[standings.Standing]) -> int | None:
    """The last one on the leaderboard who'd play in the semifinal or the final. Only until the first of those starts."""
    if _undecided(t) and not t.finished_at:
        n = len(through(t)[0])
        return board[n - 1].player.id if 0 < n < len(board) else None
    if not t.last_stages or t.finished_at or not t.started or any(r.stage for r in t.started):
        return None
    playing = [s.player.id for s in board if s.player.kind == "player"]
    size = STAGE_SIZE[t.last_stages[0]]
    return playing[size - 1] if len(playing) > size else None


def _best(t: Tournament, stage: str) -> tuple[list[int], bool]:
    """Who plays in the semifinal or the final, the best first, and whether chance had to decide between equals."""
    board, size, lot = [s for s in leaderboard(t) if s.player.kind == "player"], STAGE_SIZE[stage], {}
    for s in board:
        # Whoever hasn't played at all comes last, and between equals the better single round counts, then the next best.
        rounds = sorted((p for p in s.rounds if p is not None), reverse=True)
        lot[s.player.id] = (not rounds, s.rank, [-p for p in rounds]), random()
    order = sorted(lot, key=lambda n: lot[n])
    if len(order) < size:
        raise ServiceError(tr("There are fewer than {n} players. Choose a smaller cutoff in the settings.", n=size) if size > 4 else tr("A round needs at least four players."))
    before = next((r for r in reversed(t.started) if r.stage), None)
    if before:                                                       # the best two of each table. If somebody left, the next best
        tables = [[n for n in order if n in {seat.entry_id for seat in table}] for table in before.tables]
        first = [n for n in order if any(n in table[:2] for table in tables)]
        return (first + [n for n in order if n not in first])[:size], any(len(table) > 2 and lot[table[1]][0] == lot[table[2]][0] for table in tables)
    return order[:size], len(order) > size and lot[order[size - 1]][0] == lot[order[size]][0]


def who_plays(t: Tournament, stage: str) -> str:
    """In a round after the cut, in words."""
    if stage == t.last_stages[0]:
        return tr("The best {n} on the leaderboard play it.", n=STAGE_SIZE[stage])
    return best_two(t, t.last_stages[t.last_stages.index(stage) - 1])


def best_two(t: Tournament, stage: str) -> str:
    """What the best at each table get in a round after the cut that isn't the final."""
    return tr("The best two at each table go to the final.") if stage == "semifinal" else tr("The best two at each table go on.")


def above_the_line(t: Tournament) -> str:
    where = "" if t.knockout else t.last_stages[0]
    return tr("Whoever is above the thick line goes to the semifinal.") if where == "semifinal" else \
        tr("Whoever is above the thick line goes to the final.") if where == "final" else tr("Whoever is above the thick line goes on.")


def by_lot(t: Tournament) -> bool:
    """Whether chance chose somebody for the semifinal or the final that's being prepared."""
    if t.knockout:
        return t.draft is not None and bool(t.started) and through(t)[1]
    return t.draft is not None and bool(t.draft.stage) and _best(t, t.draft.stage)[1]


def totals(t: Tournament, rounds: Sequence[Round], part: str = "") -> list[standings.Standing]:
    """Everyone's place if only these rounds counted, and all of them the same. `part`: see _games."""
    entries = {e.id: e for e in t.entries if e.kind not in ("substitute", "waiting")}
    tables = [[{entries.get(n, n): points for n, points in table_points(table).items()} for table in _games(r, part)] for r in rounds]
    aside = [{seat.entry_id for table in _games(r, "side") for seat in table.seats} for r in rounds] if part else []
    counts = [[p for p in r.penalties if not p.removed_by and (not part or (p.entry_id in aside[n]) == (part == "side"))] for n, r in enumerate(rounds)]
    scores = [{e: n for table in at for e, n in table.items() if isinstance(e, Entry)} for at in tables]
    penalties = [standings.Penalty(entries[p.entry_id], n, p.points, p.off) for n, at in enumerate(counts) for p in at
                 if p.entry_id in entries and p.off != "others"]
    for at, r, given in zip(scores, rounds, counts):
        for p in given:
            for entry in others(r, p.entry_id) if p.off == "others" else ():
                if entry.id in entries:
                    at[entry] = at.get(entry, 0) + p.points
    if t.ruleset == "riichi":
        penalties += [standings.Penalty(entries[n], at, riichi.CHOMBO, "match") for at, r in enumerate(rounds) for table in _games(r, part)
                      for n in _chombos(table) if n in entries]
    options = standings.Options(**t.ranking)
    wins = {entries[n]: won for n, won in _wins(rounds, part).items() if n in entries} if options.ties == "wins" else None
    return standings.standings(entries.values(), scores, penalties, options, wins, tables,
                               riichi.Options(**t.scoring).bonus if t.ruleset == "riichi" else (0, 0, 0, 0))


def check_not_finished(t: Tournament, admin: bool = False) -> None:
    """`admin`: one who uses their powers can still correct it."""
    if t.finished_at and not admin:
        raise ServiceError(tr("This tournament is finished. An organizer can open it again."), 403)


def _expect(t: Tournament, number: int, here: Round | None) -> None:
    """Refuse what was asked on a page that somebody else has made out of date."""
    if (here.number if here else len(t.rounds) + 1) != number:
        raise ServiceError(tr("Somebody else has changed this round. Look at it again first."), 409)


def draw(db: Session, t: Tournament, number: int, how: str) -> Round:
    """Prepare the next round, or prepare it again. Nobody can sign up in the middle of it."""
    with alone(db):
        return _draw(db, t, number, how)


def _draw(db: Session, t: Tournament, number: int, how: str) -> Round:
    if how not in SEATINGS:
        raise ServiceError(tr("That can't be done."))
    draft = t.draft
    _expect(t, number, draft)
    check_not_finished(t)
    if t.open_round:
        raise ServiceError(tr("Close this first: {what}.", what=round_name(t.open_round.number, t.open_round.stage)))
    if draft is None and t.knockout and t.started and t.started[-1].stage == "final":
        raise ServiceError(tr("The final has been played, so there are no more rounds."))
    if draft is None and number > t.all_rounds and not t.knockout:
        raise ServiceError(tr("All {n} rounds have been drawn. To play more, change the number of rounds.", n=t.all_rounds))
    players = [e.id for e in t.entries if e.kind == "player"]
    substitutes = [e.id for e in t.entries if e.kind == "substitute"]
    if len(players) + min(len(substitutes), 3) < 4 or not players:
        raise ServiceError(tr("A round needs at least four players."))
    played, stage, main = [_seating(r) for r in t.started], t.stage_at(number), 0
    if t.knockout:
        how = "random" if how == "ladder" else how                   # its tables aren't in any order
        found, main = _knockout_tables(t, players, substitutes, played, how)
        stage = {0: "final", 1: "semifinal"}.get(len(seating.knockout(main * 4 + (0 if t.started else len(found.sitting_out)), t.winners_only(number))) - 1, "")
    elif stage:
        best, how = _best(t, stage)[0], "score"
        n = len(best) // 4                                           # tables. The best two only meet in the final
        if n > 1 and stage != t.last_stages[0]:                      # nor do those who were just at the same table meet again, if that's possible
            found = seating.draw(best, (), played, {player: i for i, player in enumerate(best)}, balanced=True)
        else:
            found = seating.seat([[best[i], best[2 * n - 1 - i], best[2 * n + i], best[4 * n - 1 - i]] for i in range(n)], played)
    elif how == "random":
        found, plan = seating.planned(players, substitutes, played, _plan_of(t), t.rounds_planned, again=draft is not None)
        t.schedule = [[r.tables, r.sitting_out] for r in plan]
    else:
        found = seating.draw(players, substitutes, played, _ranks(t, how, players), balanced=how == "balanced")
    if draft is None:
        draft = Round(number=number, seating=how, stage=stage, main_tables=main)
        t.rounds.append(draft)
    else:
        draft.seating, draft.stage, draft.main_tables = how, stage, main
        draft.seats.clear()
        db.flush()
    draft.seats += [Seat(entry_id=player, table=n, seat=seat) for n, table in enumerate(found.tables, 1) for seat, player in enumerate(table)]
    draft.seats += [Seat(entry_id=player, table=0, seat=seat) for seat, player in enumerate(found.sitting_out)]
    db.commit()
    db.refresh(draft)
    return draft


def _plan_of(t: Tournament) -> list[seating.Seating]:
    return [seating.Seating([tuple(table) for table in tables], out) for tables, out in t.schedule or []]


def planned_ahead(t: Tournament) -> list[seating.Seating]:
    """The rounds after those that are drawn, if they're planned, with entries' ids. They're drawn like this unless the players or the seating change."""
    if t.knockout or t.seating != "random" or not t.rounds or t.finished_at:
        return []
    players, substitutes = ([e.id for e in t.entries if e.kind == kind] for kind in ("player", "substitute"))
    return seating.ahead(players, substitutes, [_seating(r) for r in t.rounds], _plan_of(t)[:t.rounds_planned])


def plan_repeats(t: Tournament) -> int | None:
    """How many pairs meet more than once in the rounds that are planned, if the one that's being prepared is from a plan for all of them."""
    plan = _plan_of(t)[:t.rounds_planned]
    if t.knockout or t.draft is None or t.draft.stage or t.draft.seating != "random" or len(plan) < t.rounds_planned or t.rounds_planned < 2:
        return None
    return seating.meeting_again_in([*(_seating(r) for r in t.rounds), *plan[len(t.rounds):]])


def _knockout_tables(t: Tournament, players: list[int], substitutes: list[int], played: list[seating.Seating], how: str) -> tuple[seating.Seating, int]:
    """The knockout's tables and then those of the second chance, and how many the first are."""
    if not t.started:                                                # whoever has no table goes on without playing
        found = seating.draw(players, substitutes)
        return found, len(found.tables)
    on = through(t)[0]
    if not on:
        raise ServiceError(tr("A round needs at least four players."))
    # Those who came first are at different tables as far as that's possible, and people who've met aren't at the same one.
    main = seating.draw(on, (), played, {n: i for i, n in enumerate(on)}, balanced=True)
    rest = [n for n in players if n not in on] if t.second_chance == "yes" else []
    if not rest:
        return main, len(main.tables)
    ranks = None if how == "random" else {s.player.id: s.rank for s in totals(t, t.started, "side")}
    side = seating.draw(rest, substitutes, played, ranks, balanced=how == "balanced")
    return seating.Seating(main.tables + side.tables, side.sitting_out), len(main.tables)


def _draft(t: Tournament, number: int) -> Round:
    if t.draft is None:
        raise ServiceError(tr("This round has started, so its seats can't change."), 409)
    _expect(t, number, t.draft)
    return t.draft


def swap(db: Session, t: Tournament, number: int, one: int, other: int) -> None:
    """Two people in the round that's being prepared take each other's seats."""
    r = _draft(t, number)
    a, b = (next((seat for seat in r.seats if seat.id == n), None) for n in (one, other))
    if a is None or b is None or a is b:
        raise ServiceError(tr("Pick two different players."))
    if t.knockout and t.started and (0 < a.table <= r.main_tables) != (0 < b.table <= r.main_tables):
        raise ServiceError(tr("One of them is in the knockout and the other isn't. If somebody left, mark them as withdrawn, and draw again."))
    (a.table, a.seat), (b.table, b.seat) = (b.table, b.seat), (a.table, a.seat)
    db.commit()
    db.refresh(r)


def start(db: Session, t: Tournament, number: int) -> Round:
    """Everyone can see it from now on, and the scoring rules are fixed."""
    r = _draft(t, number)
    check_not_finished(t)
    r.started_at = utcnow()
    r.game_tables = [GameTable(number=n) for n in range(1, len(r.tables) + 1)]
    r.clock_left = r.minutes and r.minutes * 60                      # it's started by itself, once everyone has found their table
    db.commit()
    for n, seats in enumerate(r.tables, 1):
        push.tell(db, [seat.entry.user_id for seat in seats], "table", lambda: (tr("You play at table {n}", n=n), f"{t.name} · {tr('Second chance') if 0 < r.main_tables < n else round_name(r.number, r.stage)}"), f"{t.path}/round/{r.number}/table/{n}", tag=t.path)
    return r


def set_clock(db: Session, t: Tournament, number: int, action: str, minutes: str = "") -> None:
    """`action`: "start", "pause", "more" or "less" (CLOCK_STEP minutes), "set" (to `minutes`), or "remove"."""
    r = t.open_round
    if r is None or r.number != number:
        raise ServiceError(tr("This round isn't being played any more."), 409)
    left, running, most = r.seconds_left, r.clock_ends is not None, NUMBERS["minutes"][1]
    if action == "remove":
        r.clock_left = r.clock_ends = None
        db.commit()
        return
    if action == "set":
        if not re.fullmatch(r"[0-9]{1,4}", minutes.strip()) or not 1 <= int(minutes) <= most:
            raise ServiceError(tr("{what}: from {least} to {most}.", what=tr("Minutes"), least=1, most=most))
        left = int(minutes) * 60
    elif left is None:
        raise ServiceError(tr("This round has no clock yet. Set its time first."))
    elif action in ("more", "less"):
        left = min(max(left + (CLOCK_STEP if action == "more" else -CLOCK_STEP) * 60, 0), most * 60)
    elif action in ("start", "pause"):
        if running == (action == "start"):                           # somebody else was faster, or it was tapped twice
            return
        running = not running
    else:
        raise ServiceError(tr("Nothing was changed."))
    r.clock_left, r.clock_ends = (None, utcnow() + timedelta(seconds=left)) if running else (left, None)
    db.commit()


def meeting_again(t: Tournament, r: Round) -> int:
    return len(seating.meeting_again(_seating(r), [_seating(x) for x in t.started if x.number < r.number]))


def close(db: Session, t: Tournament, who: str, number: int, sure: bool = False) -> None:
    """From now on only officials can change the round's scores."""
    r = t.open_round
    if r is None or r.number != number:
        raise ServiceError(tr("Somebody else has changed this round. Look at it again first."), 409)
    if not sure and not all(table.done for table in r.game_tables):
        raise ServiceError(tr("Some tables haven't finished. Tick the box to close the round anyway."))
    r.clock_left, r.clock_ends = r.seconds_left, None
    r.closed_at = utcnow()
    changelog.note(t, who, "closed", r.number)
    db.commit()


def reopen(db: Session, t: Tournament, who: str, number: int) -> None:
    check_not_finished(t)
    r = t.rounds[-1] if t.rounds else None
    if r is None or r.number != number or not r.closed_at:
        raise ServiceError(tr("Only the latest round can be opened again, before the next one is drawn."), 409)
    r.closed_at = None
    changelog.note(t, who, "reopened-round", r.number)
    db.commit()


def finish(db: Session, t: Tournament, who: str) -> None:
    if not t.started or t.open_round:
        raise ServiceError(tr("Close the round that's being played first."))
    if t.draft:
        t.rounds.remove(t.draft)
    if not t.finished_at:
        changelog.note(t, who, "finished")
    t.finished_at = t.finished_at or utcnow()
    db.commit()


def unfinish(db: Session, t: Tournament, who: str) -> None:
    if t.finished_at:
        changelog.note(t, who, "unfinished")
    t.finished_at = None
    db.commit()
