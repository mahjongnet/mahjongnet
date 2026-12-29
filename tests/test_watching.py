"""Watching games that are being played, and the log of finished ones, without an account."""

import re
from datetime import timedelta

from sqlalchemy import select

from mahjongnet import watching
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, CasualHand, Club
from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)


def live(b):
    page = b.get("/").text
    start = page.index('data-live="now"')
    return page[start:page.index("</div>", start)]


def words(page):
    return re.sub(r"<[^>]+>", "", page)


def stamp(b):
    return b.get("/").text.split('data-stamp="')[1].split('"')[0]


def test_a_casual_game(browser):
    budi, visitor = browser("budi"), browser()
    assert "Being played now" not in live(visitor)
    path = opened(budi, ["@budi", "Sari", "Pak Joko", "Dewi"])
    before = stamp(visitor)
    assert visitor.get("/", headers={"X-Live": before}).status_code == 304
    assert "budi 0" in words(live(visitor)).replace("+0", "0") and f'href="{path}"' in live(visitor)
    send(budi, path, **WIN)
    assert visitor.get("/", headers={"X-Live": before}).status_code == 200 and stamp(visitor) != before
    assert "budi +210" in words(live(visitor)) and "1 hand" in live(visitor)
    assert "Hand 1" in visitor.get(path).text and "There are none yet" in visitor.get("/log").text
    budi.submit(f"{path}/end", ended="1")
    assert path not in live(visitor)
    log = visitor.get("/log").text
    assert "budi +210" in log and f'href="{path}"' in log and "Hand 1" in visitor.get(path).text
    budi.submit(f"{path}/end")                                       # played on after all
    assert path in live(visitor) and path not in visitor.get("/log").text
    budi.submit(f"{path}/delete", sure="1")
    assert path not in live(visitor) and path not in visitor.get("/log").text


def test_tables_that_nobody_ended(browser):
    budi = browser("budi")
    paths = [opened(budi, ["@budi", "Sari", "Pak Joko", "Dewi"]) for _ in range(2)]
    with SessionLocal() as db:                                       # one with a hand, and one without
        first = db.scalar(select(CasualGame).order_by(CasualGame.id))
        seats = [p.id for p in first.seated]
    assert send(budi, paths[0], who=seats, **WIN).status_code == 200
    with SessionLocal() as db:
        for one in [*db.scalars(select(CasualGame)), *db.scalars(select(CasualHand))]:
            one.created_at -= watching.IDLE + timedelta(minutes=1)
        db.commit()
    page, log = live(browser()), budi.get("/log").text
    assert paths[0] not in page and paths[1] not in page and paths[0] in log and paths[1] not in log
    send(budi, paths[0], 2, who=seats, **WIN)
    assert paths[0] in live(browser()) and paths[0] not in budi.get("/log").text


def test_a_tournament(event):  # noqa: F811
    guest = event.browser()
    assert event.path in live(guest) and event.path not in guest.get("/log").text
    assert guest.get("/").text.count(f'href="{event.path}"') == 1      # and not among the coming ones, too
    before = stamp(guest)
    assert event.boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"}).status_code == 200
    assert stamp(guest) != before and "Hand 1" in guest.get(f"{event.path}/round/1/table/1").text
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    event.boss.submit(f"{event.path}/finish", done="1")
    log = guest.get("/log").text
    assert event.path in log and "1. Player" in log and event.path not in live(guest)


def test_pages(browser, monkeypatch):
    monkeypatch.setattr(watching, "PER_PAGE", 2)
    budi = browser("budi")
    for n in range(3):
        path = opened(budi, ["@budi", f"Sari {n}", "Pak Joko", "Dewi"])
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).order_by(CasualGame.id.desc())).seated]
        send(budi, path, who=who, **WIN)
        budi.submit(f"{path}/end", ended="1")
    guest = browser()
    one, two = guest.get("/log").text, guest.get("/log?page=2").text
    assert "Sari 2" in one and "Sari 1" in one and "Sari 0" not in one and "Older" in one and "Newer" not in one
    assert "Sari 0" in two and "Sari 1" not in two and "Older" not in two and "Newer" in two
    assert guest.get("/log?page=0").status_code in (400, 404, 422)
    guest.submit("/language", code="id")
    assert "Riwayat sesi" in guest.get("/log").text and guest.get("/").status_code == 200


def test_picking_clubs(browser, monkeypatch):
    budi, guest = browser("budi"), browser()
    paths = {}
    for name in ("jakarta", "bogor", "empty"):
        budi.submit("/new-club", title=f"Klub {name.title()}", name=name)
    for name in ("jakarta", "bogor", "-"):
        paths[name] = opened(budi, ["@budi", "Sari", "Pak Joko", "Dewi"], club=name)
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).order_by(CasualGame.id.desc())).seated]
        send(budi, paths[name], who=who, **WIN)
        budi.submit(f"{paths[name]}/end", ended="1")
        if name == "jakarta":
            assert "No club" not in guest.get("/log").text               # nothing to choose from yet

    def shown(address):
        page = guest.get(address).text
        return {name for name, path in paths.items() if f'href="{path}"' in page}, re.findall(r'aria-current="true">.*?</span>([^<]+)</a>', page)
    assert shown("/log") == ({"jakarta", "bogor", "-"}, [])
    assert shown("/log?club=jakarta") == ({"jakarta"}, ["Klub Jakarta"])
    assert shown("/log?club=jakarta&club=-") == ({"jakarta", "-"}, ["Klub Jakarta", "No club"])
    assert shown("/log?club=-") == ({"-"}, ["No club"])
    assert shown("/log?club=nowhere") == ({"jakarta", "bogor", "-"}, [])
    page = guest.get("/log?club=jakarta").text
    assert "Klub Empty" not in page                                      # nothing was played there
    assert 'href="/log?club=bogor&amp;club=jakarta"' in page and 'href="/log?club=jakarta&amp;club=-"' in page
    assert page.count('href="/log" rel="nofollow" aria-current="true"') == 1      # pressed again, it's everything
    monkeypatch.setattr(watching, "PER_PAGE", 1)
    page = guest.get("/log?club=jakarta&club=-").text
    assert 'href="/log?club=jakarta&amp;club=-&amp;page=2"' in page
    assert shown("/log?club=jakarta&club=-&page=2")[0] == {"jakarta"}


def test_many_clubs(browser, monkeypatch):
    clubs = [Club(name=f"club{n}", title=f"Klub {n:02}") for n in range(15)]
    monkeypatch.setattr(watching, "holders", lambda db: (clubs, True))
    monkeypatch.setattr(watching, "log", lambda *_: ([], False))
    guest = browser()
    page = guest.get("/log").text
    first, rest = page.split('<nav class="tabs"')[1].split("</nav>")
    assert first.count("<a ") == 11 and "No club" in first and "No club" not in rest and "Klub 14" in rest      # it's never folded away
    assert '<details class="more"><summary>More clubs' in page
    assert '<details class="more" open><summary>More clubs' in guest.get("/log?club=club14").text
