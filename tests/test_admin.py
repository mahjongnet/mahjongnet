"""Admins of the server can change everything, once they've confirmed that they want to."""

import re

import pytest

from mahjongnet import accounts
from mahjongnet import admin as admins
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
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
    assert "data-correct" not in page and f'action="{path}/end"' not in page and "/hand-over" not in page
    assert admin.submit(f"{path}/hand-over", username="sari").status_code == 403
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
    assert admin.submit(f"{path}/hand-over", username="sari").status_code == 303 and "Table run by sari" in budi.get(path).text
    assert admin.submit(f"{path}/hand-over", username="budi").status_code == 303 and "@boss (admin)" in budi.get(path).text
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


def test_games_that_have_ended(admin, browser):
    budi = browser("budi")
    path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"])
    send(budi, path, **WIN)
    budi.submit(f"{path}/end", ended="1")
    assert "data-correct" not in budi.get(path).text and "data-correct" not in admin.get(path).text
    turn_on(admin)
    page = admin.get(path).text
    hand, revision = hand_of(page)                                   # they needn't open it again
    assert f'action="{path}/name"' in page and f'action="{path}/seats"' not in page and 'data-can=""' in page
    draw = {"revision": revision, "draw": True, "winner": None}
    assert budi.post(f"{path}/hands/{hand}", json=draw, headers=JS).status_code == 403
    assert admin.post(f"{path}/hands/{hand}", json=draw, headers=JS).status_code == 200
    page = budi.get(path).text
    assert "Corrected by @boss (admin)" in page and "Final scores" in page
    assert send(admin, path, 2, **WIN).status_code == 403            # a new hand would be odd there
    admin.submit(f"{path}/delete", sure="1")
    assert "deleted the casual game of budi, Ani, Pak Joko, Dewi" in admin.get("/admin/log").text


def test_finished_tournaments(browser):
    event = Event(browser)
    admin = browser()
    admin.submit("/login", username="admin1", password="red dragon 13")
    table, hands = event.table(), f"{event.table()}/hands"
    assert event.boss.post(hands, json={"id": "the-only-hand", **WON}, headers=JS).status_code == 200
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    event.boss.submit(f"{event.path}/finish", done="1")
    assert "data-correct" not in event.boss.get(table).text
    turn_on(admin)
    hand, revision = hand_of(admin.get(table).text)
    draw = {"revision": revision, "draw": True, "winner": None}
    assert event.boss.post(f"{hands}/{hand}", json=draw, headers=JS).status_code == 403
    assert admin.post(f"{hands}/{hand}", json=draw, headers=JS).status_code == 200
    entry = re.search(r'<option value="(\d+)">', admin.get(f"{event.path}/penalties").text)[1]
    given = {"round": "1", "entry": entry, "points": "5", "off": "raw", "reason": "Late"}
    assert event.boss.submit(f"{event.path}/penalties", **given).status_code == 403 and admin.submit(f"{event.path}/penalties", **given).status_code == 303
    assert event.boss.submit(f"{event.path}/delete", sure="1").status_code == 400
    assert admin.submit(f"{event.path}/delete", name="Piala Jakarta").status_code == 303 and admin.get(event.path).status_code == 404


PAGES = ("overview", "people", "people/budi", "clubs", "settings", "log")


def test_the_admin_page_is_only_for_admins(admin, browser):
    budi = browser("budi")
    a_club(budi)
    for page in PAGES:
        assert budi.get(f"/admin/{page}").status_code == 403 and browser().get(f"/admin/{page}").status_code in (303, 403)
        asked = admin.get(f"/admin/{page}")
        assert asked.status_code == 403 and "Yes, use my admin powers" in asked.text
    for path in ("people/budi/admin", "people/budi/suspend", "people/budi/password", "settings", "settings/reset"):
        assert budi.submit(f"/admin/{path}", on="1").status_code == admin.submit(f"/admin/{path}", on="1").status_code == 403
    assert "/admin/overview" in admin.get("/settings").text
    assert turn_on(admin, "/admin/overview") == "/admin/overview"
    pages = {page: admin.get(f"/admin/{page}") for page in PAGES}
    assert all(answer.status_code == 200 for answer in pages.values())
    assert "@budi" in pages["people"].text and "Klub Jakarta (Organizer)" in pages["people"].text and "Klub Jakarta" in pages["clubs"].text
    assert "turned on their admin powers" in pages["log"].text
    assert admin.get("/admin/people/nobody").status_code == admin.submit("/admin/people/budi/nonsense").status_code == 404


def test_finding_people(admin, browser):
    a_club(browser("budi"))
    browser("sari")
    turn_on(admin)

    def found(query):
        return set(re.findall(r'href="/admin/people/(\w+)"', admin.get(f"/admin/people?{query}").text))
    assert found("") == {"boss", "budi", "sari"} and found("q=@SAR") == {"sari"} and found("q=%25") == set()
    assert found("show=admins") == {"boss"} and found("show=organizers") == {"budi"} and found("show=referees") == found("show=suspended") == set()


def test_permissions(admin, browser):
    budi = browser("budi")
    turn_on(admin)
    admin.submit("/admin/people/budi/clubs", on="1")
    assert "Can start clubs" in admin.get("/admin/people").text
    admin.submit("/admin/people/budi/admin", on="1")
    assert "Use admin powers" in budi.get("/").text
    assert admin.submit("/admin/people/boss/admin", on="").status_code == 400        # one is always left
    assert admin.submit("/admin/people/budi/suspend", on="1").status_code == admin.submit("/admin/people/budi/password").status_code == 400
    admin.submit("/admin/people/budi/admin", on="")
    assert "Use admin powers" not in budi.get("/").text and budi.submit("/admin").status_code == 403
    log = admin.get("/admin/log").text
    assert "let budi start clubs" in log and "made budi an admin" in log and "took budi&#39;s admin role away" in log


def test_suspending(admin, browser):
    budi = browser("budi")
    a_club(budi)
    budi.submit("/c/jakarta/invitations", kind="player", uses="1", days="7")
    invitation = re.search(r"http://testserver(/join/[\w-]+)", budi.get("/c/jakarta/invitations").text)[1]
    turn_on(admin)
    admin.submit("/admin/people/budi/suspend", on="1")
    assert "Log in" in budi.get("/").text and browser().get(invitation).status_code == 404
    refused = budi.submit("/login", username="budi", password="red dragon 13")
    assert refused.status_code == 403 and "This account is suspended." in refused.text
    assert "suspended" not in budi.submit("/login", username="budi", password="wrong one 99").text
    admin.submit("/admin/people/budi/suspend", on="")
    assert budi.submit("/login", username="budi", password="red dragon 13").status_code == 303
    admin.submit("/admin/people/budi/logout")
    assert "Log in" in budi.get("/").text


def test_site_settings(admin, browser):
    before = {key: getattr(settings, key) for key in admins.SETTINGS}
    good = {"name": "Berau Mahjong", "contact": "@boss", "source_url": "https://example.org/code", "open_invites": "1", "clubs_per_day": "2"}
    try:
        turn_on(admin)
        for wrong in ({"name": " "}, {"source_url": "javascript:alert(1)"}, {"clubs_per_day": "-1"}):
            assert admin.submit("/admin/settings", **good | wrong).status_code == 400 and settings.name == before["name"]
        admin.submit("/admin/settings", **good)
        page = browser().get("/").text
        assert "Berau Mahjong" in page and "@boss" in page and "https://example.org/code" in page and "Sign up" not in page
        assert browser().submit("/register", username="eve", password="red dragon 13").status_code == 403
        for key, value in before.items():
            setattr(settings, key, value)
        with SessionLocal() as db:                                   # as when the server starts again
            admins.load(db)
        assert settings.name == "Berau Mahjong" and settings.open_signups is False and settings.clubs_per_day == 2
        assert "open_signups: True → False" in admin.get("/admin/log").text
        admin.submit("/admin/settings/reset")
        assert {key: getattr(settings, key) for key in admins.SETTINGS} == admins.FROM_FILE == before
        assert "Use what config.toml says again" not in admin.get("/admin/settings").text
    finally:
        for key, value in before.items():
            setattr(settings, key, value)


def reset_link(admin):
    page = admin.submit("/admin/people/budi/password")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store" and 'class="segno"' in page.text
    return re.search(r'data-copy="http://testserver(/reset/[^"]+)"', page.text)[1]


def test_resetting_a_password(admin, browser, monkeypatch):
    budi, phone = browser("budi"), browser()
    turn_on(admin)
    old, link = reset_link(admin), reset_link(admin)
    assert "Log in" in budi.get("/").text and budi.submit("/login", username="budi", password="red dragon 13").status_code == 403
    assert link not in admin.get("/admin/people/budi").text and "chosen a new one yet" in admin.get("/admin/people/budi").text
    assert "reset the password of budi" in admin.get("/admin/log").text
    for wrong in (old, link[:-9] + ("a" if link[-9] != "a" else "b") + link[-8:], "/reset/nonsense"):                  # only the latest, unchanged
        assert phone.get(wrong).status_code == phone.submit(wrong, password="green dragon 14").status_code == 404
    assert "@budi" in phone.get(link).text and phone.get(link).status_code == 200                       # looking doesn't use it up
    assert phone.post(link, data={"password": "green dragon 14"}).status_code == 403
    assert phone.submit(link, password="short").status_code == 400
    assert phone.submit(link, password="green dragon 14").status_code == 303 and "you&#39;re logged in" in phone.get("/").text
    assert phone.get(link).status_code == browser().submit(link, password="white dragon 15").status_code == 404
    assert budi.submit("/login", username="budi", password="green dragon 14").status_code == 303
    assert "chosen a new one yet" not in admin.get("/admin/people/budi").text


def test_reset_links_end(admin, browser, monkeypatch):
    budi = browser("budi")
    turn_on(admin)
    link = reset_link(admin)
    admin.submit("/admin/people/budi/suspend", on="1")
    assert budi.get(link).status_code == 404 and admin.submit("/admin/people/budi/password").status_code == 400
    admin.submit("/admin/people/budi/suspend", on="")
    link = reset_link(admin)
    assert budi.get(link).status_code == 200
    monkeypatch.setattr(accounts, "RESET_DAYS", -1)
    assert budi.get(link).status_code == 404
