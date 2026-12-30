"""Suggesting people while their name is written, adding them to a tournament, and addresses with https."""

import os
import subprocess
import sys

import pytest

from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, User
from test_web import a_club, a_tournament


def names(b, q=""):
    return [p["username"] for p in b.get("/people", params={"q": q}).json()]


def test_suggestions(browser):
    boss = browser("budi")
    for name in ("sari", "santi", "sa_1", "wei"):
        browser(name)
    browser("rina").submit("/settings/profile", display_name="Rina Sanjaya")
    assert names(boss, "@") == names(boss) == ["budi", "rina", "sa_1", "santi", "sari", "wei"]
    assert names(boss, "sa") == ["sa_1", "santi", "sari", "rina"]    # also by a word of their name
    assert names(boss, "SAR") == ["sari"] and names(boss, "sa_") == ["sa_1"] and names(boss, "%") == [] == names(boss, "ari")
    boss.submit("/play/new", seat0="@budi", seat1="@sari", seat2="Tamu", seat3="Dewi")
    assert names(boss, "sa") == ["sari", "sa_1", "santi", "rina"]    # those they have played with first
    r = browser().get("/people?q=s")
    assert r.status_code == 403 and r.json() == []


def test_fields_that_suggest(browser):
    boss = browser("budi")
    a_club(boss)
    boss.submit("/play/new", seat0="@budi", seat1="Bo", seat2="Tamu", seat3="Dewi")
    seats = boss.get("/play/new").text
    assert seats.count("data-people=") == 4 and "data-accounts" not in seats and '<option value="Bo">' in seats      # guests can be named, and are suggested
    for path in ("/messages", "/c/jakarta/settings"):
        assert "data-accounts" in boss.get(path).text, path


def test_adding_accounts_to_a_tournament(browser):
    boss, sari = browser("budi"), browser("sari")
    sari.submit("/settings/profile", display_name="Sari W.")
    a_club(boss)
    path = a_tournament(boss, 0)
    assert boss.submit(f"{path}/players", names="1. @sari\nWei\n").status_code == 303
    with SessionLocal() as db:
        assert [(e.name, e.user_id) for e in db.query(Entry)] == [("Sari W.", db.query(User).filter_by(username="sari").one().id), ("Wei", None)]
    assert path in sari.get("/u/sari").text and 'data-taken="sari"' in boss.get(f"{path}/players").text
    for wrong, why in (("Ani\n@nobody", "no account called @nobody"), ("Ani\n@sari", "twice: @sari"), ("Ani\n@budi\n@Budi", "twice: @budi")):
        r = boss.submit(f"{path}/players", names=wrong)
        assert r.status_code == 400 and why in r.text and "Ani\n" in r.text                         # what they wrote isn't lost
    with SessionLocal() as db:
        assert db.query(Entry).count() == 2


def test_copying_an_invitation(browser):
    boss = browser("budi")
    a_club(boss)
    boss.submit("/c/jakarta/invitations", kind="player", uses="1", days="7")
    page = boss.get("/c/jakarta/invitations").text
    assert 'data-copy="http://testserver/join/' in page and "Click or tap to copy" in page


@pytest.mark.parametrize("given, used", [
    ("http://app.mahyong.club/", "https://app.mahyong.club"), ("https://a.example.com", "https://a.example.com"), ("http://localhost:8000", None), ("http://localhost", None),
    ("http://192.168.1.5", None), ("http://a.example.com:8000", None), ("http://mahjong.local", None), ("http://[::1]", None)])
def test_a_domain_name_gets_https(given, used):
    run = "from mahjongnet.config import settings; print(settings.base_url, settings.secure_cookies)"
    out = subprocess.run([sys.executable, "-c", run], env=os.environ | {"MAHJONGNET_BASE_URL": given}, check=True, capture_output=True, text=True).stdout.split()
    assert out == [used or given, str((used or given).startswith("https"))]


def test_stored_addresses_get_https(tmp_path):
    run = """
from mahjongnet import accounts, urls
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal, init_db
init_db()
with SessionLocal() as db:
    settings.base_url = "http://a.example.com"
    accounts.register(db, "budi", "red dragon 13")
    settings.base_url = "https://a.example.com"
    accounts.use_https(db); accounts.use_https(db)
    user = accounts.find(db, "budi")
    print(user.ap_id, user.inbox)
"""
    out = subprocess.run([sys.executable, "-c", run], env=os.environ | {"MAHJONGNET_DB": str(tmp_path / "x.db")}, check=True, capture_output=True, text=True).stdout.split()
    assert out == ["https://a.example.com/u/budi", "https://a.example.com/ap/u/budi/inbox"]
