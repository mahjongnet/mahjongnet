"""Admins of the server can change everything, once they've confirmed that they want to."""

import re

import pytest

from mahjongnet.web import deps
from test_casual import WIN, opened, send, totals
from test_play import JS, Event
from test_play import WIN as WON
from test_web import a_club

ON = "Your admin powers are on."


@pytest.fixture
def admin(browser):
    return browser("boss")


def turn_on(b, next="/"):
    answer = b.submit("/admin", next=next)
    assert answer.status_code == 303
    return answer.headers["location"]


def hand_of(page):
    found = re.search(r'data-correct="[^"]*id&#34;: (\d+)[^"]*?revision&#34;: (\d+)', page)
    return int(found[1]), int(found[2])


def test_only_admins_and_only_after_confirming(admin, browser):
    budi, guest = browser("budi"), browser()
    assert "Use admin powers" in admin.get("/").text and ON not in admin.get("/").text
    for b in (budi, guest):
        assert "admin powers" not in b.get("/").text
        assert b.get("/admin").status_code in (303, 403) and b.submit("/admin").status_code in (303, 403)
        assert ON not in b.get("/").text
    assert admin.post("/admin").status_code == 403                   # another site can't do it
    assert "Yes, use my admin powers" in admin.get("/admin?next=/log").text and ON not in admin.get("/").text
    assert turn_on(admin, "/log") == "/log" and ON in admin.get("/log").text and "60 minutes" in admin.get("/").text
    assert turn_on(admin, "https://example.org/") == "/"
    admin.submit("/admin/off")
    assert ON not in admin.get("/").text


def test_powers_run_out(admin, monkeypatch):
    turn_on(admin)
    now = deps.time.time()
    monkeypatch.setattr(deps.time, "time", lambda: now + deps.POWERS_LAST + 1)
    assert ON not in admin.get("/").text and admin.get("/invitations").status_code == 403


def test_logging_out_ends_them(admin):
    turn_on(admin)
    admin.submit("/logout")
    admin.submit("/login", username="boss", password="red dragon 13")
    assert "Use admin powers" in admin.get("/").text and ON not in admin.get("/").text


def test_clubs_and_profiles(admin, browser):
    budi = browser("budi")
    a_club(budi)
    page = admin.get("/c/jakarta/settings")                          # it offers them, and leads back
    assert page.status_code == 403 and 'name="next" value="/c/jakarta/settings"' in page.text and "Yes, use my admin powers" in page.text
    assert "Yes, use my admin powers" not in browser("sari").get("/c/jakarta/settings").text
    changed = admin.submit("/c/jakarta/settings", title="Mine")
    assert changed.status_code == 403 and "Nothing was changed." in changed.text and "New tournament" not in admin.get("/c/jakarta").text
    assert admin.submit("/u/budi/profile", display_name="X").status_code == admin.submit("/u/budi/clubs", allow="1").status_code == 403
    turn_on(admin)
    assert admin.get("/c/jakarta/settings").status_code == 200 and "New tournament" in admin.get("/c/jakarta").text
    assert admin.submit("/c/jakarta/settings", title="Glodok").status_code == 303 and "Glodok" in budi.get("/c/jakarta").text
    assert "Edit this profile" in admin.get("/u/budi").text and "Edit this profile" not in budi.get("/u/boss").text
    assert admin.submit("/u/budi/profile", display_name="Budi S.", about="Hi").status_code == 303 and "Budi S." in budi.get("/u/budi").text
    assert budi.submit("/u/boss/profile", display_name="X").status_code == 403


def test_their_invitations_outlast_the_powers(admin, browser):
    a_club(browser("budi"))
    turn_on(admin)
    admin.submit("/c/jakarta/invitations", kind="referee")
    path = re.search(r"http://testserver(/join/[\w-]+)", admin.get("/c/jakarta/invitations").text)[1]
    admin.submit("/admin/off")
    assert browser().get(path).status_code == 200


def test_casual_games(admin, browser):
    budi = browser("budi")
    a_club(browser("sari"))
    path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"])
    assert send(budi, path, **WIN).status_code == 200
    page = admin.get(path).text
    assert "data-correct" not in page and f'action="{path}/end"' not in page
    refused = send(admin, path, 2, **WIN)
    assert refused.status_code == 403 and "Turn them on" in refused.json()["error"]
    turn_on(admin)
    page = admin.get(path).text
    assert f'action="{path}/seats"' in page and "Only you can change anything" not in page
    assert send(admin, path, 2, **WIN).status_code == 200
    hand, revision = hand_of(budi.get(path).text)
    assert admin.post(f"{path}/hands/{hand}", json={"revision": revision, "draw": True, "winner": None}, headers=JS).status_code == 200
    assert "Corrected by @boss (admin)" in budi.get(path).text and totals()["budi"][1] == 210
    assert admin.submit(f"{path}/seats", seat0="@budi", seat1="Ani", seat2="Pak Joko", seat3="Wei").status_code == 303
    assert admin.submit(f"{path}/club", club="jakarta").status_code == 303 and "Klub Jakarta" in budi.get(path).text      # which isn't theirs
    admin.submit(f"{path}/end", ended="1")
    assert "Final scores" in budi.get(path).text
    assert admin.submit(f"{path}/end").status_code == 303 and "Final scores" not in budi.get(path).text
    assert "can still play on" not in admin.get(path).text
    assert admin.submit(f"{path}/delete", sure="1").status_code == 303 and budi.get(path).status_code == 404


def test_tournaments(browser):
    event = Event(browser)
    admin = browser()
    admin.submit("/login", username="admin1", password="red dragon 13")
    table = event.table()

    def add(n):
        return admin.post(f"{table}/hands", json={"id": f"admin-hand-{n}", **WON}, headers=JS).status_code
    assert add(1) == 403 and admin.submit(f"{event.path}/settings").status_code == admin.get(f"{event.path}/codes").status_code == 403
    turn_on(admin)
    assert add(1) == 200 and "Entered by @admin1 (admin)" in event.boss.get(table).text
    assert admin.get(f"{event.path}/settings").status_code == admin.get(f"{event.path}/codes").status_code == 200


def test_messages_stay_private(admin, browser):
    budi, sari = browser("budi"), browser("sari")
    budi.submit("/messages/sari", text="Between us")
    turn_on(admin)
    assert all("Between us" not in admin.get(p).text for p in ("/messages", "/messages/sari", "/messages/budi", "/u/sari"))
    assert "Between us" in sari.get("/messages/budi").text
