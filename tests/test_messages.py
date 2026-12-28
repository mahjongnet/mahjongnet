"""Private messages, and those to everyone in a club."""

import pytest
from sqlalchemy import func, select

from mahjongnet import messages, ratelimit
from mahjongnet.db import SessionLocal
from mahjongnet.models import Message


def count():
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Message))


@pytest.fixture
def people(browser):
    return browser("budi"), browser("sari"), browser("wei")


def test_between_two(people, browser):
    budi, sari, wei = people
    assert browser().get("/messages/sari").headers["location"].startswith("/login") and browser().submit("/messages/sari", text="Hi").status_code == 303 and count() == 0
    assert sari.submit("/messages/wei", text=" Hello <b>\n\nsee mahyong.club ").status_code == 303
    assert "New messages" in wei.get("/").text and "New messages" not in sari.get("/").text
    inbox = wei.get("/messages")
    assert "1 new" in inbox.text and "Hello &lt;b&gt;" in inbox.text and inbox.headers["cache-control"] == "no-store"
    page = wei.get("/messages/sari")
    assert "Hello &lt;b&gt;\n\nsee <a" in page.text and page.headers["cache-control"] == "no-store"
    assert "New messages" not in wei.get("/").text and "1 new" not in wei.get("/messages").text
    # Not even the server's admin sees it on the site.
    for address in ("/messages", "/messages/sari", "/messages/wei", "/u/wei"):
        assert "Hello" not in budi.get(address).text
    wei.submit("/messages/sari", text="Hi yourself")
    assert "Hi yourself" in sari.get("/messages/wei").text and "You:" in wei.get("/messages").text


def test_page_updates_itself(people):
    _, sari, wei = people
    sari.submit("/messages/wei", text="One")
    stamp = wei.get("/messages/sari").text.split('data-stamp="')[1].split('"')[0]
    assert wei.get("/messages/sari", headers={"X-Live": stamp}).status_code == 304
    sari.submit("/messages/wei", text="Two")
    assert "Two" in wei.get("/messages/sari", headers={"X-Live": stamp}).text and "New messages" not in wei.get("/").text


def test_what_is_refused(people, monkeypatch):
    _, sari, wei = people
    assert sari.submit("/messages/sari", text="Me").status_code == 400 and sari.submit("/messages/nobody", text="Hi").status_code == 404
    assert sari.submit("/messages/wei", text=" \n ").status_code == 400 and sari.get("/messages?to=@nobody").status_code == 404
    assert sari.get("/messages?to=@wei").headers["location"] == "/messages/wei#write"
    long = sari.submit("/messages/wei", text="x" * 4001)
    assert long.status_code == 400 and "x" * 4001 in long.text and count() == 0
    assert sari.submit("/messages/wei", text="x" * 4000).status_code == 303 and "x" * 4000 in wei.get("/messages/sari").text
    sari.submit("/messages/wei", text="Twice")
    sari.submit("/messages/wei", text="Twice")
    assert count() == 2
    assert sari.post("/messages/wei", data={"text": "No token"}).status_code == 403
    monkeypatch.setattr(ratelimit.messages, "limit", 3)
    assert sari.submit("/messages/wei", text="3").status_code == 303 and sari.submit("/messages/wei", text="Not lost").status_code == 429
    assert "Not lost" in sari.submit("/messages/wei", text="Not lost").text and count() == 3
    monkeypatch.setattr(ratelimit.new_conversations, "limit", 1)
    assert wei.submit("/messages/budi", text="New").status_code == 303 and wei.submit("/messages/sari", text="An answer").status_code == 303


def test_blocking(people):
    budi, sari, wei = people
    sari.submit("/messages/wei", text="Before")
    wei.submit("/messages/sari/block", on="1")
    assert sari.submit("/messages/wei", text="After").status_code == 403 and wei.submit("/messages/sari", text="Me").status_code == 403 and count() == 1
    assert "Unblock" in wei.get("/messages/sari").text and "Before" in wei.get("/messages/sari").text
    budi.submit("/new-club", title="Klub Bogor", name="bogor")
    for name in ("sari", "wei"):
        budi.submit("/c/bogor/people", username=name, role="member")
    wei.submit("/messages/budi/block", on="1")
    budi.submit("/c/bogor/message", text="Everyone")
    assert "Everyone" in sari.get("/messages").text and "Everyone" not in wei.get("/messages").text
    wei.submit("/messages/sari/block", on="")
    assert sari.submit("/messages/wei", text="After").status_code == 303


def test_to_a_club(people, browser):
    budi, sari, wei = people
    rina = browser("rina")
    sari.submit("/new-club", title="Klub Bogor", name="bogor")
    assert sari.submit("/c/bogor/message", text="Anybody?").status_code == 400
    sari.submit("/c/bogor/people", username="wei", role="referee")
    sari.submit("/c/bogor/people", username="rina", role="member")
    for b in (wei, rina):
        assert b.get("/c/bogor/message").status_code == 403 and b.submit("/c/bogor/message", text="Hi").status_code == 403 and 'href="/c/bogor/message"' not in b.get("/c/bogor").text
    assert "Send to 2 people" in sari.get("/c/bogor/message").text
    for _ in range(2):                                               # tapped twice
        assert sari.submit("/c/bogor/message", text="No games on Friday").status_code == 303
    assert count() == 2
    page = rina.get("/messages/sari").text
    assert "No games on Friday" in page and "To everyone in Klub Bogor" in page and "wei" not in page
    assert "No games" not in sari.get("/messages").text and "2 people" in sari.get("/c/bogor/message").text
    rina.submit("/messages/sari", text="A pity")
    assert "A pity" in sari.get("/messages").text and "A pity" not in wei.get("/messages/sari").text and "A pity" not in sari.get("/messages/wei").text
    for n in range(4):
        assert sari.submit("/c/bogor/message", text=f"More {n}").status_code == 303
    assert sari.submit("/c/bogor/message", text="Too many").status_code == 429
    sari.submit("/c/bogor/delete", sure="1")                         # what was sent stays
    assert "No games on Friday" in rina.get("/messages/sari").text and "To everyone in bogor" in rina.get("/messages/sari").text


def test_pages(people, monkeypatch):
    _, sari, wei = people
    monkeypatch.setattr(messages, "PER_PAGE", 2)
    for n in range(3):
        sari.submit("/messages/wei", text=f"Number {n}")
    new, old = wei.get("/messages/sari").text, wei.get("/messages/sari?page=2").text
    assert "Number 2" in new and "Number 0" not in new and new.index("Number 1") < new.index("Number 2") and "Number 0" in old and "data-stamp" not in old
