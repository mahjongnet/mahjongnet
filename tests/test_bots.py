"""Accounts with which a computer plays."""

import pytest
from sqlalchemy import select

from mahjongnet import clubs
from mahjongnet.db import SessionLocal
from mahjongnet.errors import ServiceError
from mahjongnet.models import CasualGame, Club, Tournament, User
from test_admin import turn_on
from test_api import WIN, Program, key_of, seats
from test_web import a_club, a_tournament

PEOPLE = {"seat0": "@boss", "seat1": "@sari", "seat2": "Joko", "seat3": "Dewi"}


def clubs_of(name):
    with SessionLocal() as db:
        return [c.name for c in db.scalars(select(Club)) if any(r.user.username == name for r in c.roles)]


def is_bot(name):
    with SessionLocal() as db:
        return db.scalar(select(User.bot).where(User.username == name))


def club_of(path):
    with SessionLocal() as db:
        game = db.scalar(select(CasualGame).where(CasualGame.code == path.split("/")[-1]))
        return game.club and game.club.name


def test_marking_an_account(browser):
    boss, sari, robo = browser("boss"), browser("sari"), browser("robo")
    a_club(boss)
    with SessionLocal() as db:
        clubs.set_role(db, db.scalar(select(Club)), "robo", "member")
    assert clubs_of("robo") == ["jakarta"]
    cup = a_tournament(boss, 3)
    boss.submit(f"{cup}/players", names="@robo")
    assert "which isn&#39;t finished" in robo.submit("/settings/bot").text and not is_bot("robo")
    with SessionLocal() as db:
        for t in db.scalars(select(Tournament)):
            db.delete(t)
        db.commit()
    assert "can&#39;t be a bot" in boss.submit("/settings/bot").text and not is_bot("boss")
    assert "Does a computer play" in robo.get("/settings/keys").text
    assert robo.submit("/settings/bot").status_code == 303 and is_bot("robo") and clubs_of("robo") == []
    assert "Only an admin of this server" in robo.get("/settings/keys").text
    assert '<span class="mark">Bot</span>' in browser().get("/u/robo").text and '<span class="mark">Bot</span>' not in sari.get("/u/sari").text
    # It stays out of clubs and tournaments.
    with SessionLocal() as db:
        club, robot = db.scalar(select(Club)), clubs.accounts.find(db, "robo")
        for add in (lambda: clubs.add_member(db, club, "robo"), lambda: clubs.join(db, club, robot), lambda: clubs.set_role(db, club, "robo", "organizer")):
            with pytest.raises(ServiceError, match="club"):
                add()
        assert not clubs.may_start(robot)
    cup = a_tournament(boss, 3)
    assert "Bots can&#39;t play in tournaments" in boss.submit(f"{cup}/players", names="@robo").text
    # Only an admin undoes it.
    turn_on(boss)
    boss.submit("/admin/people/robo/bot", on="")
    assert not is_bot("robo")
    boss.submit("/admin/people/robo/bot", on="1")
    assert is_bot("robo") and "as a bot" in boss.get("/admin/log").text and "Mark this account as a bot" not in boss.get("/admin/people/robo").text


def test_only_organizer(browser):
    boss, sari = browser("boss"), browser("sari")
    a_club(boss)
    with SessionLocal() as db:
        clubs.set_role(db, db.scalar(select(Club)), "sari", "organizer")
        clubs.set_role(db, db.scalar(select(Club)), "boss", "")
    assert "only organizer of Klub Jakarta" in sari.submit("/settings/bot").text and not is_bot("sari")


def test_games_with_a_bots_account(browser):
    boss, sari, robo = browser("boss"), browser("sari"), browser("robo")
    a_club(boss)
    robo.submit("/settings/bot")
    ask, public = Program(browser(), key_of(boss)), Program(browser())
    assert "bot-accounts" in public("GET", "")["features"] and public("GET", "/people/robo")["bot"] and not public("GET", "/people/sari")["bot"]
    path = boss.submit("/play/new", **PEOPLE | {"seat2": "@robo"}, ruleset="zung-jung", club="jakarta").headers["location"]
    assert club_of(path) is None and "Change the club" not in boss.get(path).text and "A computer plays here" in boss.get(path).text
    assert "belong to clubs" in boss.submit(f"{path}/club", club="jakarta").text and club_of(path) is None
    # Opened by a bot for people: no club either, but it counts.
    assert club_of(robo.submit("/play/new", **PEOPLE, ruleset="zung-jung", club="jakarta").headers["location"]) is None
    game = ask("POST", "/games", 201, {"players": ["@boss", "@sari", "Joko", "Dewi"], "ruleset": "zung-jung", "club": "jakarta"})
    path, page = f"/games/{game['code']}", f"/play/{game['code']}"
    # Before the first hand a bot can still come, and go.
    ask("POST", f"{path}/seats", 200, {"players": ["@boss", "@sari", "@robo", "Dewi"]})
    assert club_of(page) is None
    back = ask("POST", f"{path}/seats", 200, {"players": ["@boss", "@sari", "Joko", "Dewi"]})
    assert not any(p["bot"] for p in back["players"])
    boss.submit(f"{page}/club", club="jakarta")
    assert club_of(page) == "jakarta"
    ask("POST", f"{path}/hands", 200, {"id": "program-hand-1", "seats": seats(back), **WIN})
    # Afterwards nobody can make the game worthless with one, in any way.
    joko = next(p["id"] for p in back["players"] if p["name"] == "Joko")
    for players, bots in ((["@boss", "@sari", "@robo", "Dewi"], []), (["@boss", "@sari", "Bot Ani", "Dewi"], [2])):
        ask("POST", f"{path}/seats", 400, {"players": players, "bots": bots})
    assert "can&#39;t join a game" in boss.submit(f"{page}/name", player=str(joko), name="@robo").text
    now = ask("GET", path)
    assert not any(p["bot"] for p in now["players"]) and now["club"]["name"] == "jakarta" and seats(now) == seats(back)
    ask("POST", f"{path}/end")
    assert len(public("GET", "/leaderboard?ruleset=zung-jung")["lines"]) == 4


def test_it_leaves_the_leaderboard(browser):
    boss, robo = browser("boss"), browser("robo")
    ask, public = Program(browser(), key_of(boss)), Program(browser())
    game = ask("POST", "/games", 201, {"players": ["@boss", "@robo", "Joko", "Dewi"], "ruleset": "zung-jung"})
    ask("POST", f"/games/{game['code']}/hands", 200, {"id": "program-hand-1", "seats": seats(game), **WIN})
    ask("POST", f"/games/{game['code']}/end")
    assert len(public("GET", "/leaderboard?ruleset=zung-jung")["lines"]) == 4
    robo.submit("/settings/bot")                                     # the others keep what they won against it before
    assert sorted(line["name"] for line in public("GET", "/leaderboard?ruleset=zung-jung")["lines"]) == sorted(["boss", "Joko", "Dewi"])
