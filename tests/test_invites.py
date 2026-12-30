"""Closed servers, which are the default: people need an invitation, and not everyone can start a club."""

import os
import re
import subprocess
import sys
from datetime import timedelta

import pytest
from sqlalchemy import select

from conftest import PASSWORD
from mahjongnet import ratelimit
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
from mahjongnet.models import Invite, User, utcnow
from test_web import a_club, a_tournament


@pytest.fixture
def closed(monkeypatch):
    monkeypatch.setattr(settings, "open_signups", False)
    monkeypatch.setattr(settings, "open_clubs", False)


@pytest.fixture
def admin(closed, browser):
    b = browser("boss")                                              # the first account needs no invitation
    b.submit("/admin")                                               # and has confirmed that they want to use their powers
    return b


def link(b, where, **form):
    assert b.submit(f"{where}/invitations", **form).status_code == 303
    return re.search(r"http://testserver(/join/[\w-]+)", b.get(f"{where}/invitations").text)[1]


def join(b, path, name):
    return b.submit("/register", username=name, password=PASSWORD, invitation=path.removeprefix("/join/"))


@pytest.fixture
def budi(admin, browser):
    """Has been invited to start a club, and did."""
    b = browser()
    assert join(b, link(admin, ""), "budi").headers["location"] == "/new-club"
    a_club(b)
    return b


def person(name):
    with SessionLocal() as db:
        return db.scalar(select(User).where(User.username == name))


def test_closed_is_the_default():
    env = {k: v for k, v in os.environ.items() if not k.startswith("MAHJONGNET_OPEN")}
    code = "from mahjongnet.config import settings as s; print(s.open_signups, s.open_clubs)"
    assert subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout.split() == ["False", "False"]


def test_the_first_account(closed, browser):
    b = browser()
    assert "Create the admin" in b.get("/").text and 'name="username"' in b.get("/register").text
    assert b.submit("/register", username="boss", password=PASSWORD).status_code == 303
    assert person("boss").is_admin
    guest = browser()
    assert "Create the admin" not in guest.get("/").text and "by invitation" in guest.get("/").text
    page = guest.get("/register").text
    assert "by invitation" in page and 'name="username"' not in page
    assert guest.submit("/register", username="eve", password=PASSWORD).status_code == 403
    assert guest.get("/nodeinfo/2.1").status_code != 200 or not guest.get("/nodeinfo/2.1").json()["openRegistrations"]


def test_inviting_players(budi, browser):
    path = link(budi, "/c/jakarta", kind="player", uses="2")
    sari, wei = browser(), browser()
    assert "budi invites you to be a member of Klub Jakarta" in sari.get(path).text
    assert sari.submit("/register", username="x", password=PASSWORD, invitation=path[6:]).status_code == 400
    assert join(sari, path, "sari").headers["location"] == "/c/jakarta"
    assert join(wei, path, "wei").status_code == 303                 # the failed attempt didn't count
    assert browser().get(path).status_code == join(browser(), path, "eve").status_code == 404
    assert person("eve") is None and not person("sari").is_admin
    # An account is all they get.
    assert sari.get("/new-club").status_code == sari.submit("/new-club", title="Mine", name="mine").status_code == 403
    assert sari.get("/c/jakarta/settings").status_code == sari.get("/c/jakarta/new").status_code == sari.submit("/c/jakarta/new").status_code == 403
    assert sari.get("/invitations").status_code == sari.submit("/invitations").status_code == 403
    assert sari.submit("/u/sari/clubs", allow="1").status_code == 403 and not person("sari").can_start_clubs
    assert "Start a club" not in sari.get("/").text and "Invited by" not in sari.get("/u/sari").text


def test_inviting_officials(budi, browser):
    path = link(budi, "/c/jakarta", kind="referee", uses="50")       # only ever for one
    sari = browser()
    join(sari, path, "sari")
    assert "Referee" in sari.get("/c/jakarta").text and browser().get(path).status_code == 404
    assert sari.get("/c/jakarta/new").status_code == 403 and "New tournament" not in sari.get("/c/jakarta").text              # only organizers
    path = link(budi, "/c/jakarta", kind="organizer")                # for somebody who has an account
    assert "to be an organizer of Klub Jakarta" in sari.get(path).text
    sari.submit(path)
    assert sari.get("/c/jakarta/settings").status_code == 200
    path = link(budi, "/c/jakarta", kind="referee")
    sari.submit(path)                                                # this would only take something away
    assert sari.get("/c/jakarta/settings").status_code == 200 and browser().get(path).status_code == 200


def test_when_links_stop(budi, admin, browser):
    guest = browser()
    path = link(budi, "/c/jakarta", kind="player", uses="5")
    with SessionLocal() as db:
        n = db.scalar(select(Invite.id).where(Invite.code == path[6:]))
    admin.submit(f"/invitations/{n}/withdraw")                       # that page is for the server's own
    assert guest.get(path).status_code == 200
    budi.submit(f"/c/jakarta/invitations/{n}/withdraw")
    assert guest.get(path).status_code == 404
    path = link(budi, "/c/jakarta", kind="player")
    with SessionLocal() as db:
        db.scalar(select(Invite).where(Invite.code == path[6:])).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert guest.get(path).status_code == 404 and path not in budi.get("/c/jakarta/invitations").text
    path = link(budi, "/c/jakarta", kind="player")
    admin.submit("/c/jakarta/people", username="boss", role="organizer")
    admin.submit("/c/jakarta/people", username="budi", role="")
    assert guest.get(path).status_code == 404                        # whoever made it has no say any more
    assert guest.get("/join/x").status_code == 404


def test_wrong_invitations(budi):
    for wrong in ({"kind": "founder"}, {"kind": "x"}, {"uses": "0"}, {"uses": "201"}, {"uses": "9" * 5000}, {"uses": "²"}, {"days": "999"}):
        assert budi.submit("/c/jakarta/invitations", **wrong).status_code == 400


def test_who_can_start_clubs(admin, budi, browser):
    sari = browser()
    join(sari, link(budi, "/c/jakarta", kind="player"), "sari")
    page = admin.get("/u/sari").text
    assert "Invited by budi" in page and "Let them start clubs" in page
    admin.submit("/u/sari/clubs", allow="1")
    assert sari.submit("/new-club", title="Bandung", name="bandung").status_code == 303
    admin.submit("/u/sari/clubs", allow="")
    assert sari.submit("/new-club", title="Bogor", name="bogor").status_code == 403
    assert sari.get("/c/bandung/settings").status_code == 200        # what they have stays theirs
    path = link(admin, "")
    assert "invites you to start a club here" in sari.get(path).text
    assert sari.submit(path).headers["location"] == "/new-club" and sari.get("/new-club").status_code == 200


def test_a_club_on_one_wifi(budi, browser):
    path = link(budi, "/c/jakarta", kind="player", uses="30")
    for n in range(ratelimit.signups.limit + 2):
        assert join(browser(), path, f"player{n}").status_code == 303


def test_deleting_a_club_with_invitations(budi, browser):
    path = link(budi, "/c/jakarta", kind="player", uses="5")
    join(browser(), path, "sari")
    assert budi.submit("/c/jakarta/delete", sure="1").status_code == 303
    assert browser().get(path).status_code == 404 and person("sari")


def test_tournaments_say_how_to_get_in(budi, browser):
    path = a_tournament(budi, 0, signup="accounts", date=(utcnow() + timedelta(days=3)).date().isoformat())
    page = browser().get(path).text
    assert "Ask Klub Jakarta for one" in page and "Create an account" not in page


def friend_link(b, **form):
    assert b.submit("/invite", **form).status_code == 303
    return re.search(r"http://testserver(/join/[\w-]+)", b.get("/invite").text)[1]


def test_inviting_friends(budi, admin, browser, monkeypatch):
    sari, wei = browser(), browser()
    join(sari, link(budi, "/c/jakarta", kind="player"), "sari")
    assert 'href="/invite"' in sari.get("/more").text and browser().get("/invite").status_code == 303
    path = friend_link(sari, uses="2")
    assert "sari invites you to join." in wei.get(path).text
    assert join(wei, path, "wei").headers["location"] == "/"
    assert person("wei").invited_by_id == person("sari").id and not person("wei").is_admin and not person("wei").can_start_clubs
    assert wei.get("/new-club").status_code == 403 and "don't need it" in wei.get(path).text.replace("&#39;", "'")
    # Everyone only sees and withdraws their own.
    n = int(re.search(r"/invite/(\d+)/withdraw", sari.get("/invite").text)[1])
    assert path not in admin.get("/invitations").text and path not in wei.get("/invite").text
    wei.submit(f"/invite/{n}/withdraw")
    admin.submit(f"/invitations/{n}/withdraw")
    assert browser().get(path).status_code == 200
    monkeypatch.setattr(settings, "open_invites", False)             # also stops the links there are
    assert browser().get(path).status_code == 404 and sari.get("/invite").status_code == sari.submit("/invite").status_code == 403
    assert 'href="/invite"' not in sari.get("/more").text
    monkeypatch.setattr(settings, "open_invites", True)
    sari.submit(f"/invite/{n}/withdraw")
    assert browser().get(path).status_code == 404


def test_who_sees_the_members(budi, browser):
    sari, wasit, eve, visitor = browser(), browser(), browser(), browser()
    join(sari, link(budi, "/c/jakarta", kind="player"), "sari")
    join(wasit, link(budi, "/c/jakarta", kind="referee"), "wasit")
    join(eve, friend_link(budi), "eve")

    def seen():
        """Who sees sari on the club's page, and the club on hers."""
        for b in (budi, wasit, sari, eve, visitor):
            page = b.get("/c/jakarta").text
            assert 'href="/u/budi"' in page and 'href="/u/wasit"' in page and "Klub Jakarta" in b.get("/u/budi").text and "Klub Jakarta" in b.get("/u/wasit").text
        listed = ["Members (1)" in b.get("/c/jakarta").text for b in (budi, wasit, sari, eve, visitor)]
        assert listed == ["Klub Jakarta" in b.get("/u/sari").text for b in (budi, wasit, sari, eve, visitor)]
        return listed
    assert seen() == [True, True, True, False, False]                # unless the club wants it otherwise
    assert "Only the club&#39;s members see this list." in sari.get("/c/jakarta").text
    assert sari.submit("/c/jakarta/settings", title="Klub Jakarta", members="everyone").status_code == 403
    budi.submit("/c/jakarta/settings", title="Klub Jakarta", members="everyone")
    assert seen() == [True] * 5 and "see this list" not in sari.get("/c/jakarta").text
    budi.submit("/c/jakarta/settings", title="Klub Jakarta", members="nonsense")
    assert seen() == [True] * 5
    budi.submit("/c/jakarta/settings", title="Klub Jakarta", members="members")
    assert seen() == [True, True, True, False, False]


def test_members_invite_members(budi, browser, monkeypatch):
    sari, wei, eve = browser(), browser(), browser()
    join(sari, link(budi, "/c/jakarta", kind="player"), "sari")
    assert "Members (1)" in budi.get("/c/jakarta").text and "Members (" not in browser().get("/c/jakarta").text
    assert "Klub Jakarta" in budi.get("/u/sari").text and "Klub Jakarta" not in browser().get("/u/sari").text
    assert 'href="/c/jakarta/invitations"' in sari.get("/c/jakarta").text and 'href="/c/jakarta/invitations"' in sari.get("/invite").text
    assert 'name="kind"' not in sari.get("/c/jakarta/invitations").text
    path = link(sari, "/c/jakarta", uses="2")
    assert "sari invites you to be a member of Klub Jakarta" in wei.get(path).text
    assert join(wei, path, "wei").headers["location"] == "/c/jakarta" and "Members (2)" in sari.get("/c/jakarta").text
    assert [sari.submit("/c/jakarta/invitations", **wrong).status_code for wrong in ({"kind": "referee"}, {"kind": "organizer"}, {"uses": "11"})] == [403, 403, 400]
    # Members see their own links, organizers all of them.
    theirs = link(budi, "/c/jakarta", kind="player")
    assert theirs not in sari.get("/c/jakarta/invitations").text and "Made by sari" in budi.get("/c/jakarta/invitations").text
    n = int(re.search(r"/invitations/(\d+)/withdraw", budi.get("/c/jakarta/invitations").text)[1])
    sari.submit(f"/c/jakarta/invitations/{n}/withdraw")
    assert browser().get(theirs).status_code == 200
    # Somebody with an account can become a member, and isn't one before.
    join(eve, friend_link(sari), "eve")
    assert eve.get("/c/jakarta/invitations").status_code == eve.submit("/c/jakarta/invitations").status_code == 403
    eve.submit(path)
    assert "Members (3)" in eve.get("/c/jakarta").text
    path = link(sari, "/c/jakarta")
    monkeypatch.setattr(settings, "open_invites", False)
    assert browser().get(path).status_code == 404 and sari.submit("/c/jakarta/invitations").status_code == 403
    assert budi.get("/c/jakarta/invitations").status_code == 200
    monkeypatch.setattr(settings, "open_invites", True)
    budi.submit("/c/jakarta/people", username="sari", role="")
    assert browser().get(path).status_code == 404 and sari.get("/c/jakarta/invitations").status_code == 403


def test_limits_for_friends(budi):
    for wrong in ({"uses": "11"}, {"uses": "0"}, {"days": "999"}):
        assert budi.submit("/invite", **wrong).status_code == 400
    assert [budi.submit("/invite").status_code for _ in range(6)] == [303] * 5 + [400]


def test_usernames_stay(browser):
    page = browser().get("/register").text
    assert "it can never be changed" in page and "can be changed at any time" in page
    assert "can&#39;t be changed" in browser("boss").get("/settings").text


def test_in_indonesian(admin, budi, browser):
    path = link(budi, "/c/jakarta", kind="referee")
    for b, addresses in ((admin, ("/invitations", "/invite", "/u/budi", "/settings")), (budi, ("/c/jakarta/invitations", path)), (browser(), ("/", "/register", path))):
        b.submit("/language", code="id")
        for address in addresses:
            assert not re.search(r"\b(the|Invite|invites|them|Accounts?)\b", re.sub(r"<[^>]*>", " ", b.get(address).text)), address
