"""A tournament on the phones of players and spectators: the live view, one table, and the tools on its page."""

from sqlalchemy import select

from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Seat, User
from test_play import WIN, Event, send
from test_web import a_club, a_tournament


def test_the_live_view(browser):
    event = Event(browser)
    guest, path = browser(), f"{event.path}/live"
    page = guest.get(path).text
    assert "Round 1" in page and 'class="clock' in page and page.count("data-row>") == 2 and page.count("data-person=") == 8
    assert page.count('<span data-where><strong>Table') == 8 and 'data-first="tables"' in page and 'data-me=""' in page
    stamp = page.split('data-stamp="')[1].split('"')[0]
    assert guest.get(path, headers={"X-Live": stamp}).status_code == 304
    send(event.scorer(), event.table(), **WIN)
    assert guest.get(path, headers={"X-Live": stamp}).status_code == 200
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    page = guest.get(path).text
    assert "Round 1 is over" in page and "Nobody is playing right now." in page and 'data-first="board"' in page and "data-entry=" in page
    assert guest.get("/tournament/999/live").status_code == 404
    assert "Pantau langsung" in guest.get(path, headers={"accept-language": "id"}).text


def test_before_the_first_round(browser):
    browser("admin1")
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 8)
    page = browser().get(f"{path}/live").text
    assert "Not started" in page and 'data-first="names"' in page and page.count("data-person=") == 8 and "data-where" not in page
    assert browser().get(f"{path}/live/1").status_code == 404
    assert f'{path}/live"' not in browser().get(path).text and "calendar.ics" in browser().get(path).text


def test_one_table(browser):
    event = Event(browser)
    guest = browser()
    page = guest.get(f"{event.path}/live/1").text
    assert page.count('class="side ') == 4 and "side-0 deals" in page and "The last hand" not in page and f"{event.path}/live/2" in page
    send(event.scorer(), event.table(), **WIN)
    page = guest.get(f"{event.path}/live/1").text
    assert "side-1 deals" in page and "The last hand" in page and event.table() in page
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert "Round closed" in guest.get(f"{event.path}/live/1").text
    event.start(2)                                                   # it stays with the table's number
    page = guest.get(f"{event.path}/live/1").text
    assert "Round 2" in page and event.table(1, 2) in page and "Round closed" not in page
    assert [guest.get(f"{event.path}/live/{n}").status_code for n in (0, 2, 3)] == [404, 200, 404]


def test_the_tools(browser):
    event = Event(browser)
    tools = lambda b: b.get(event.path).text.split("data-tabs")[1]  # noqa: E731
    page = tools(browser())
    for link in (f"{event.path}/live", f"{event.path}/live#names", "#leaderboard", "#rounds", "#players", f"{event.path}/penalties", f"{event.path}/changes", f"{event.path}/screen"):
        assert f'href="{link}"' in page, link
    assert "Your table" not in page
    player = browser("sari")
    with SessionLocal() as db:
        seat = db.scalars(select(Seat).where(Seat.table == 2)).first()
        db.get(Entry, seat.entry_id).user_id = db.scalars(select(User.id).where(User.username == "sari")).one()
        db.commit()
        entry = seat.entry_id
    assert "Your table: 2" in tools(player) and event.table(2) in tools(player)
    assert f'data-me="{entry}"' in player.get(f"{event.path}/live").text
    boss = event.boss.get(event.path).text
    assert "For organizers" in boss and boss.index("For players and spectators") < boss.index("For organizers") and 'href="#manage"' in boss and 'id="manage"' not in tools(player)
    assert boss.index("Go to: Round 1") < boss.index('id="board"')      # what they do next is in the first part
    home = player.get("/").text
    assert home.index("Your table: 2") < home.index("Being played now") and event.table(2) in home and "Your table" not in event.boss.get("/").text
