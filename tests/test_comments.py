"""Comments and reactions under tournaments, casual games and game nights."""

import re

import pytest
from sqlalchemy import func, select

from mahjongnet import comments
from mahjongnet.db import SessionLocal
from mahjongnet.models import Comment, Reaction, Tournament
from test_casual import opened
from test_club_life import a_night
from test_web import a_club, a_tournament


@pytest.fixture(params=["tournament", "play", "event"])
def place(request, browser):
    """Whoever runs it, its page and where comments go."""
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = {"tournament": lambda: a_tournament(boss), "play": lambda: opened(boss, ["@budi", "Ani", "Joko", "Dewi"], club="jakarta"), "event": lambda: a_night(boss)}[request.param]()
    return boss, path, f"/talk/{request.param}/{path.rsplit('/', 1)[-1]}"


def count(kind=Comment):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(kind))


def number(page):
    return re.search(r'name="comment" value="(\d+)"', page)[1]


def test_commenting(place, browser):
    boss, path, talk = place
    sari, wei, guest = browser("sari"), browser("wei"), browser()
    assert "Log in to comment" in guest.get(path).text and guest.submit(talk, text="Hi").headers["location"].startswith("/login")
    assert sari.submit(talk, text="Seru <b>sekali</b>!\nLagi?").headers["location"] == f"{path}#talk"
    sari.submit(talk, text="Seru <b>sekali</b>!\nLagi?")             # a button that was tapped twice
    assert count() == 1
    page = guest.get(path).text
    assert "Seru &lt;b&gt;sekali&lt;/b&gt;!" in page and 'href="/u/sari"' in page and 'name="comment"' not in page and 'name="comment"' not in wei.get(path).text
    for wrong in ("", "  \n ", "x" * 1001):
        assert sari.submit(talk, text=wrong).status_code == 400
    assert wei.submit(f"{talk}/delete", comment=number(sari.get(path).text)).status_code == 403 and count() == 1
    boss.submit(f"{talk}/delete", comment=number(boss.get(path).text))
    assert count() == 0
    sari.submit(talk, text="Oops")
    sari.submit(f"{talk}/delete", comment=number(sari.get(path).text))
    assert count() == 0


def test_reacting(place, browser):
    boss, path, talk = place
    sari, guest = browser("sari"), browser()
    for b in (boss, sari):
        b.submit(f"{talk}/react", reaction="fire")
    sari.submit(f"{talk}/react", reaction="bravo")
    pressed = lambda b: re.findall(r'value="(\w+)" title="[^"]*" aria-pressed="true"', b.get(path).text)
    assert pressed(sari) == ["bravo", "fire"] and pressed(boss) == ["fire"] and pressed(guest) == []
    assert re.search(r"On fire</span> 2</button>", guest.get(path).text)
    sari.submit(f"{talk}/react", reaction="fire")
    assert pressed(sari) == ["bravo"] and sari.submit(f"{talk}/react", reaction="nonsense").status_code == 400


def test_turning_them_off(place, browser):
    boss, path, talk = place
    sari = browser("sari")
    sari.submit(talk, text="Halo semua")
    boss.submit("/c/jakarta/settings", title="Klub Jakarta", talk="no")
    assert "Halo semua" not in sari.get(path).text and 'id="talk"' not in sari.get(path).text
    assert sari.submit(talk, text="Lagi").status_code == 403 and sari.submit(f"{talk}/react", reaction="fire").status_code == 403 and sari.get(talk).status_code == 404
    boss.submit("/c/jakarta/settings", title="Klub Jakarta")         # an older page that doesn't ask about it
    assert "Halo semua" not in sari.get(path).text
    boss.submit("/c/jakarta/settings", title="Klub Jakarta", talk="yes")
    assert "Halo semua" in sari.get(path).text


def test_blocking(place, browser):
    boss, path, talk = place
    sari, wei = browser("sari"), browser("wei")
    sari.submit(talk, text="Halo semua")
    wei.submit("/messages/sari/block", on="1")
    assert "Halo semua" not in wei.get(path).text and "Halo semua" in boss.get(path).text
    boss.submit("/messages/sari/block", on="1")
    assert sari.submit(talk, text="Halo lagi").status_code == 403 and count() == 1


def test_many(place, monkeypatch, browser):
    boss, path, talk = place
    monkeypatch.setattr(comments, "SHOWN", 2)
    for n in range(4):
        boss.submit(talk, text=f"Nomor {n}")
    page = browser().get(path).text
    assert "2 older comments" in page and "Nomor 1" not in page and page.index("Nomor 2") < page.index("Nomor 3")
    assert "Nomor 0" in browser().get(talk).text


def test_deleting_what_they_are_about(place):
    boss, path, talk = place
    boss.submit(talk, text="Halo")
    boss.submit(f"{talk}/react", reaction="wow")
    with SessionLocal() as db:
        before = [t.stamp for t in db.scalars(select(Tournament))]
    boss.submit(talk, text="Halo lagi")
    with SessionLocal() as db:
        assert [t.stamp for t in db.scalars(select(Tournament))] == before                                # the game didn't change
    r = boss.submit(f"{path}/delete", sure="1", name="Piala Jakarta")
    assert r.status_code == 303, r.text
    assert count() == count(Reaction) == 0


def test_strange_addresses(browser):
    b = browser("budi")
    for what in ("tournament/99", "tournament/x", "play/nothing", "event/1", "user/1", "tournament/99999999999999999999"):
        assert b.get(f"/talk/{what}").status_code == 404 and b.submit(f"/talk/{what}", text="Hi").status_code == 404
