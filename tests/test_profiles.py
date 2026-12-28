"""What people show about themselves, and the games they played."""

import re

import pytest

from mahjongnet import watching
from mahjongnet.accounts import clean_link
from mahjongnet.db import SessionLocal
from mahjongnet.errors import ServiceError
from mahjongnet.models import Entry, Tournament, User
from sqlalchemy import select
from test_casual import opened, send
from test_logos import png
from test_play import WIN, event  # noqa: F401  (a fixture)
from test_rankings import played


def test_links():
    assert clean_link("") == "" and clean_link(" instagram.com/budi ") == "https://instagram.com/budi" and clean_link("http://a.id/x?y=1") == "http://a.id/x?y=1"
    for bad in ("javascript:alert(1)", "javascript://a.com/%0aalert(1)", "data:text/html,x", "budi", "@budi", "https://", "https://a@b.com", 'https://a.com/"x',
                "https://a.com/a b", "https://a.com:99/", "https://[x", "https://a.com/" + "x" * 300, "//a.com"):
        with pytest.raises(ServiceError):
            clean_link(bad)


def test_profile(browser):
    budi, sari, guest = browser("budi"), browser("sari"), browser()
    assert "Edit profile" in budi.get("/u/budi").text and "Edit profile" not in sari.get("/u/budi").text and "Send a message" not in guest.get("/u/budi").text
    assert sari.submit("/settings/profile", display_name="Sari W.", about="Riichi, <b>\nmahyong.club", link="instagram.com/sari").status_code == 303
    page = guest.get("/u/sari").text
    assert "Sari W." in page and "Riichi, &lt;b&gt;\n" in page and 'href="https://mahyong.club"' in page
    assert re.search(r'<a href="https://instagram.com/sari" rel="[^"]*nofollow[^"]*">instagram.com/sari</a>', page)
    actor = guest.get("/u/sari", headers={"accept": "application/activity+json"}).json()
    assert "Riichi" in actor["summary"] and "instagram.com/sari" in actor["attachment"][0]["value"]
    wrong = sari.submit("/settings/profile", display_name="S", about="Something long", link="javascript:alert(1)")
    assert wrong.status_code == 400 and "Something long" in wrong.text and "Sari W." in guest.get("/u/sari").text
    # Only admins can empty somebody else's.
    budi.submit("/admin")
    assert guest.submit("/u/sari/empty").status_code == 303 and sari.submit("/u/budi/empty").status_code == 403
    assert "Riichi" in guest.get("/u/sari").text
    budi.submit("/u/sari/empty")
    assert "Riichi" not in guest.get("/u/sari").text and "instagram" not in guest.get("/u/sari").text


def test_avatar(browser):
    budi, sari = browser("budi"), browser("sari")

    def upload(who, data):
        csrf = re.search(r'name="csrf" value="([^"]+)"', who.get("/").text)[1]
        return who.post("/settings/avatar", data={"csrf": csrf}, files={"logo": ("x.png", data, "image/png")})
    assert budi.get("/u/sari/avatar").status_code == 404 and upload(sari, b"<svg/>").status_code == 400 and upload(browser(), png()).status_code == 303
    assert upload(sari, png()).status_code == 303
    address = re.search(r'class="avatar big" src="([^"]+)"', budi.get("/u/sari").text)[1]
    picture = browser().get(address)
    assert picture.content == png() and picture.headers["content-type"] == "image/png" and "immutable" in picture.headers["cache-control"]
    assert upload(sari, png(3, 3)).status_code == 303 and address not in budi.get("/u/sari").text
    sari.submit("/settings/avatar/remove")
    assert budi.get("/u/sari/avatar").status_code == 404 and "<img class=\"avatar" not in budi.get("/u/sari").text


def games(b, name):
    page = b.get(f"/u/{name}").text
    return page[page.index("Games played"):]


def test_history(event, monkeypatch):  # noqa: F811
    boss, sari, guest = event.boss, event.browser("sari"), event.browser()
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        seat = next(s for s in t.rounds[0].seats if s.table == 1 and s.seat == 0)
        db.get(Entry, seat.entry_id).user_id = db.scalar(select(User.id).where(User.username == "sari"))
        db.commit()
    boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    assert "There are none yet" in games(guest, "sari") and event.path in guest.get("/u/sari").text
    boss.submit(f"{event.path}/round/1/close", sure="1")
    boss.submit(f"{event.path}/finish", done="1")
    assert "+210" in games(guest, "sari") and "Place 1 of 8" in games(guest, "sari") and event.path in games(guest, "sari")
    path = played(boss, ["@budi", "@sari", "Joko", "Dewi"], 2)
    assert path in games(guest, "sari") and "−160" in games(guest, "sari") and "Place 4 of 4" in games(guest, "sari") and "With budi, Joko, Dewi" in games(guest, "sari")
    assert path in games(guest, "budi") and event.path not in games(guest, "budi")
    # Somebody who only opened the table, or never played a hand, didn't play.
    other = opened(boss, ["Ani", "Rina", "Joko", "Dewi"])
    from test_rankings import CasualGame
    with SessionLocal() as db:
        who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == other[6:])).seated]
    send(boss, other, 3, who=who, **WIN)
    boss.submit(f"{other}/seats", seat0="@sari", seat1="Rina", seat2="Joko", seat3="Dewi")
    boss.submit(f"{other}/end", ended="1")
    assert other in guest.get("/log").text and other not in games(guest, "budi") and other not in games(guest, "sari")
    monkeypatch.setattr(watching, "PER_PAGE", 1)
    assert "page=2" in games(guest, "sari") and event.path in guest.get("/u/sari?page=2").text and path not in guest.get("/u/sari?page=2").text
