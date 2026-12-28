"""Giving a guest's old results to their account."""

import re

from sqlalchemy import select

from mahjongnet import guests, statistics
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, Club, Entry, Message, Tournament, User
from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)


def places(where):
    """Of each guest, the keys of their games."""
    with SessionLocal() as db:
        found = db.scalar(select(Club).where(Club.name == where[1:])) if where[0] == "!" else db.scalar(select(User).where(User.username == where))
        return {g.name: [p.key for p in g.places] for g in guests.of(db, found)}


def hands(name):
    with SessionLocal() as db:
        s = statistics.of(db, db.scalar(select(User).where(User.username == name)))
        return s.hands, s.wins


def game(b, names, n, **values):
    path = opened(b, names, **values)
    with SessionLocal() as db:
        who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
    assert send(b, path, n, who=who, **WIN).status_code == 200
    b.submit(f"{path}/end", ended="1")
    return path


def messages():
    with SessionLocal() as db:
        return [m.text for m in db.scalars(select(Message))]


def ticks(page):
    return re.search(r"<main.*</main>", page, re.S)[0].count(" checked")


def join(b, path, guest, account, keys, **more):
    return b.submit(path, guest=guest, account=account, key=keys, **more)


def test_own_games(browser):
    b, sari = browser("budi"), browser("sari")
    first, second = game(b, ["Joko", "@budi", "Ani", "Dewi"], 1), game(b, ["joko", "@budi", "Ani", "Dewi"], 2)
    third = game(b, ["Joko", "@budi", "@sari", "Dewi"], 3)           # she's in it, so that Joko was somebody else
    keys = places("budi")["Joko"]
    assert len(keys) == 3 and hands("sari") == (1, 0)
    page = b.get("/play/guests?guest=Joko").text
    assert page.count('name="key"') == 3 and ticks(page) == 4
    assert join(b, "/play/guests", "Joko", "@sari", keys, tell="1").headers["location"] == "/play/guests"
    page = b.get("/play/guests").text
    assert "2 games now belong to sari." in page and "1 game was left out, because sari is in it already." in page and "Joko → sari" in page
    assert hands("sari") == (3, 2) and len(places("budi")["Joko"]) == 1
    assert len(messages()) == 1 and "2 games that you played as the guest “Joko”" in messages()[0]
    log = browser().get(first).text
    assert "The guest Joko now has the account @sari" in log and "sari" in log
    assert "now has the account" not in b.get(third).text
    sari.submit(f"{second}/leave")                                   # one wasn't hers after all, and nothing says any more that it was
    assert hands("sari") == (2, 1) and "sari" not in browser().get(second).text and "joko" in browser().get(second).text
    b.submit("/play/guests/separate", key=keys)
    assert hands("sari") == (1, 0) and len(places("budi")["Joko"]) == 3
    assert "Joko is a guest again, without the account @sari" in b.get(first).text and "Joko → sari" not in b.get("/play/guests").text


def test_mistakes(browser):
    b, sari = browser("budi"), browser("sari")
    game(b, ["Joko", "@budi", "Ani", "Dewi"], 1)
    keys = places("budi")["Joko"]
    page = join(b, "/play/guests", "Joko", "@nobody", keys)
    assert page.status_code == 400 and "nobody called @nobody" in page.text and ticks(page.text) == 1
    assert "Pick at least one game." in join(b, "/play/guests", "Joko", "@sari", []).text
    assert join(b, "/play/guests", "Joko", "@sari", ["g999"]).status_code == 409
    assert join(sari, "/play/guests", "Joko", "@sari", keys).status_code == 409 and hands("sari") == (0, 0)                # not her game
    assert browser().get("/play/guests").status_code == 303
    assert join(b, "/play/guests", "Joko", "sari", keys).status_code == 303 and hands("sari") == (1, 1) and not messages()
    sari.submit("/play/guests/separate", key=keys)
    assert hands("sari") == (1, 1)
    assert join(b, "/play/guests", "Joko", "@budi", keys).status_code == 409                                               # somebody has it already


def test_only_what_was_joined_here_is_undone(browser):
    b, _ = browser("budi"), browser("sari")
    game(b, ["@sari", "@budi", "Ani", "Dewi"], 1)
    with SessionLocal() as db:
        key = f"g{db.scalar(select(CasualGame)).seated[0].id}"
    b.submit("/play/guests/separate", key=[key])
    assert hands("sari") == (1, 1)


def test_clubs_and_tournaments(event):  # noqa: F811
    boss, sari = event.boss, event.browser("sari")
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        club = t.club.name
        entry = next(s.entry for s in t.rounds[0].seats if s.table == 1 and s.seat == 0)
        name, number = entry.name, entry.id
        next(e for e in t.entries if e.id != number).name = name     # two people with one name
        db.commit()
    boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    boss.submit(f"{event.path}/round/1/close", sure="1")
    boss.submit(f"{event.path}/finish", done="1")
    path = f"/c/{club}/guests"
    game(boss, [name, "Rina", "Ani", "Dewi"], 7, club=club)
    assert len(places(f"!{club}")[name]) == 3 and name not in places("budi")
    page = boss.get(f"{path}?guest={name}").text
    assert "This name is there more than once" in page and ticks(page) == 2                                     # the game, and the message
    assert sari.get(path).status_code == 403 and join(sari, path, name, "@sari", [f"t{number}"]).status_code == 403
    assert path in boss.get(f"/c/{club}/leaderboard").text and path not in sari.get(f"/c/{club}/leaderboard").text
    casual = next(k for k in places(f"!{club}")[name] if k[0] == "g")
    join(boss, path, name, "@sari", [f"t{number}", casual])
    assert hands("sari") == (2, 2)
    board = boss.get(f"/c/{club}/leaderboard").text
    assert re.search(r'href="/u/sari">sari<', board)
    assert "now has the account @sari" in boss.get(f"{event.path}/changes").text
    assert "Take your account out of this tournament" in sari.get(event.path).text
    sari.submit(f"{event.path}/leave")
    assert hands("sari") == (1, 1) and "sari" not in event.browser().get(f"{event.path}/changes").text
    with SessionLocal() as db:
        assert db.get(Entry, number).user_id is None and db.get(Entry, number).name == name
    assert sari.submit(f"{event.path}/leave").status_code == 409
