"""Taking back the last hand at once, and putting it back."""

import re
from datetime import timedelta

import pytest
from sqlalchemy import select

from mahjongnet import play
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualHand, Hand
from test_casual import WIN, opened, send
from test_changelog import log
from test_play import JS, Event


def button(page, kind):
    """What a button sends, or none if there isn't one."""
    found = re.search(rf"data-{kind}=\"([^\"]+)\"", page)
    return eval(found[1].replace("&#34;", '"').replace("&quot;", '"')) if found else None


@pytest.fixture(params=["casual", "tournament"])
def table(request, browser):
    """Whoever enters the scores, the path, how to send a hand, and where hands are kept."""
    if request.param == "casual":
        budi = browser("budi")
        path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"])
        return budi, path, lambda n: send(budi, path, n, **WIN), CasualHand
    event = Event(browser)
    path = event.table()
    return event.boss, path, lambda n: event.boss.post(f"{path}/hands", json={"id": f"phone-hand-{n}", **WIN}, headers=JS), Hand


def counted(kind):
    with SessionLocal() as db:
        return [h.client_id[-1] for h in db.scalars(select(kind).order_by(kind.id)) if not h.removed]


def tap(b, path, kind):
    data = button(b.get(path).text, kind)
    return b.post(f"{path}/hands/{data['id']}/{'remove' if kind == 'undo' else 'restore'}", json={"revision": data["revision"], "last": True}, headers=JS)


def test_there_and_back(table, browser):
    b, path, add, kind = table
    assert button(b.get(path).text, "undo") is None
    for n in (1, 2, 3):
        assert add(n).status_code == 200
    assert tap(b, path, "undo").status_code == 200
    assert button(b.get(path).text, "undo") is None                  # one tap too many doesn't take away another hand
    second = button(b.get(path).text, "remove")
    assert b.post(f"{path}/hands/{second['id']}/remove", json={"revision": second["revision"]}, headers=JS).status_code == 200
    assert counted(kind) == ["1"]
    page = b.get(path).text
    assert "The last hand was removed." in page and button(page, "undo") is None
    assert tap(b, path, "restore").status_code == 200                # the one that was removed last comes first
    assert counted(kind) == ["1", "2"]
    assert log(b.get(path).text)[0].startswith("Hand 2 was put back After: ")
    assert [line[:18] for line in log(b.get(path).text)] == ["Hand 2 was put bac", "A hand was removed", "A hand was removed"]
    assert ">Corrected<" not in b.get(path).text
    assert "data-undo" not in browser().get(path).text


def test_too_late(table, monkeypatch):
    b, path, add, kind = table
    add(1)
    first = button(b.get(path).text, "undo")
    add(2)
    r = b.post(f"{path}/hands/{first['id']}/remove", json={"revision": 1, "last": True}, headers=JS)
    assert r.status_code == 409 and counted(kind) == ["1", "2"]
    tap(b, path, "undo")
    removed = button(b.get(path).text, "restore")
    add(3)
    assert button(b.get(path).text, "restore") is None
    assert b.post(f"{path}/hands/{removed['id']}/restore", json={"revision": removed["revision"]}, headers=JS).status_code == 409
    assert counted(kind) == ["1", "3"]
    tap(b, path, "undo")
    monkeypatch.setattr(play, "UNDO", timedelta(0))
    assert button(b.get(path).text, "restore") is None and button(b.get(path).text, "undo")
