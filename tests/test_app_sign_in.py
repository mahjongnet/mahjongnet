"""Signing in to an app with a code, keys for games only, and signing out."""

import re

from sqlalchemy import select

from mahjongnet import apikeys, ratelimit
from mahjongnet.db import SessionLocal
from mahjongnet.models import ApiKey, CasualGame
from test_api import FOUR, WIN, Program, key_of, seats
from test_web import PASSWORD, a_club, a_tournament

GAME = {"players": FOUR, "ruleset": "zung-jung"}


def begin(ask, **data):
    return ask("POST", "/sign-in", 201, {"app": "Global <b>Mahjong", **data})


def sign_in(ask, b, **data):
    asked = begin(ask, **data)
    assert b.submit("/app", code=asked["code"], answer="allow").status_code == 200
    return ask("POST", "/sign-in/key", data={"secret": asked["secret"]})["key"]


def test_signing_in(browser):
    b, app = browser("budi"), Program(browser())
    assert "sign-in" in app("GET", "")["features"]
    asked = begin(app)
    assert re.fullmatch(r"[B-Z]{4}-[B-Z]{4}", asked["code"]) and asked["page"] == "http://testserver/app" and asked["interval"] == 5
    poll = lambda status=200: app("POST", "/sign-in/key", status, {"secret": asked["secret"]})
    assert poll() == {"status": "waiting"}
    assert browser().get("/app").status_code == 303                      # log in first
    assert asked["code"] not in b.get(f"/app?code={asked['code']}").text
    page = b.submit("/app", code=asked["code"].lower().replace("-", " "))
    assert "Global &lt;b&gt;Mahjong" in page.text and "@budi" in page.text and page.headers["cache-control"] == "no-store"
    assert poll() == {"status": "waiting"}                               # looking isn't allowing
    assert b.post("/app", data={"code": asked["code"], "answer": "allow"}).status_code == 403 and poll() == {"status": "waiting"}      # another site can't do it
    assert "Go back to" in b.submit("/app", code=asked["code"], answer="allow").text
    assert b.submit("/app", code=asked["code"], answer="allow").status_code == 404
    key = poll()["key"]
    poll(404)                                                            # only once
    me = Program(browser(), key)("GET", "/me")
    assert me["username"] == "budi" and me["key"] == {"name": "Global <b>Mahjong", "may_write": True, "access": "games"}
    assert "Only its own casual games" in b.get("/settings/keys").text


def test_refusing_and_mistakes(browser, monkeypatch):
    b, app = browser("budi"), Program(browser())
    asked = begin(app, access="read")
    assert "could only read" in b.submit("/app", code=asked["code"]).text
    assert "didn&#39;t get access" in b.submit("/app", code=asked["code"], answer="refuse").text
    assert app("POST", "/sign-in/key", data={"secret": asked["secret"]}) == {"status": "refused"}
    app("POST", "/sign-in/key", 404, {"secret": "x"})
    for wrong in ({"app": " "}, {"app": "A", "access": "write"}, {"app": "A", "more": 1}, {}):
        app("POST", "/sign-in", 400, wrong)
    old = begin(app)                                                     # too old
    for one in apikeys._asking.values():
        one.until = 0
    assert b.submit("/app", code=old["code"]).status_code == 404
    app("POST", "/sign-in/key", 404, {"secret": old["secret"]})
    changed = begin(app)                                                 # a new password ends this, too
    b.submit("/app", code=changed["code"], answer="allow")
    b.submit("/settings/password", old=PASSWORD, new="green dragon 14")
    assert app("POST", "/sign-in/key", data={"secret": changed["secret"]}) == {"status": "refused"}
    for _ in range(10):
        b.submit("/app", code="BBBB-BBBB")
    assert b.submit("/app", code=begin(app)["code"]).status_code == 429
    monkeypatch.setattr(ratelimit.app_codes, "limit", 1)
    app("POST", "/sign-in", 429, {"app": "A"})


def test_no_room_for_a_key(browser, monkeypatch):
    b, app = browser("budi"), Program(browser())
    monkeypatch.setattr(apikeys, "MOST", 1)
    key_of(b)
    asked = begin(app)
    assert "Delete one first" in b.submit("/app", code=asked["code"], answer="allow").text
    assert app("POST", "/sign-in/key", data={"secret": asked["secret"]}) == {"status": "waiting"}


def test_keys_for_games(browser):
    boss, _, app = browser("budi"), browser("sari"), Program(browser())
    a_club(boss)
    cup = a_tournament(boss, 4)
    boss.submit(f"{cup}/rounds")
    ask, full = Program(browser(), sign_in(app, boss)), Program(browser(), key_of(boss))
    mine, other = (one("POST", "/games", 201, GAME) for one in (ask, full))
    hand = lambda game: {"id": f"hand-of-{game['code']}", "seats": seats(game), **WIN}
    saved = ask("POST", f"/games/{mine['code']}/hands", 200, hand(mine))
    at = f"/games/{other['code']}"
    there = full("POST", f"{at}/hands", 200, hand(other))
    for method, path, data in (("POST", "/hands", hand(other)), ("PUT", f"/hands/{there['id']}", hand(other) | {"revision": there["revision"]}), ("DELETE", f"/hands/{there['id']}?revision={there['revision']}", None),
                               ("POST", f"/hands/{there['id']}/restore?revision={there['revision']}", None), ("POST", "/seats", {"players": FOUR}), ("POST", "/end", None), ("POST", "/reopen", None)):
        assert "opened with it" in ask(method, at + path, 403, data)["error"]
    table = f"{cup.replace('/tournament/', '/tournaments/')}/rounds/1/tables/1"
    for method, path in (("POST", "/hands"), ("PUT", "/hands/1"), ("DELETE", "/hands/1?revision=1"), ("POST", "/hands/1/restore?revision=1"), ("POST", "/done")):
        ask(method, table + path, 403, {} if method != "DELETE" else None)
    assert full("GET", at)["hands_played"] == 1 and not full("GET", at)["ended_at"]
    full("DELETE", f"/games/{mine['code']}/hands/{saved['id']}?revision={saved['revision']}", 204)           # a full key reaches them all
    ask("POST", f"/games/{mine['code']}/end")


def test_signing_out(browser):
    b, app = browser("budi"), Program(browser())
    ask = Program(browser(), sign_in(app, b))
    code = ask("POST", "/games", 201, GAME | {"players": ["@budi", "A", "B", "C"]})["code"]
    ask("DELETE", "/me/key", 204)
    ask("GET", "/me", 401)
    app("DELETE", "/me/key", 401)
    with SessionLocal() as db:
        assert db.scalars(select(ApiKey)).all() == [] and db.scalar(select(CasualGame).where(CasualGame.code == code)).key_id is None
    reads = Program(browser(), sign_in(app, b, access="read"))
    reads("POST", "/games", 403, GAME)
    reads("DELETE", "/me/key", 204)


def test_new_people_get_to_the_code_page(browser):
    login = browser().get("/app").headers["location"]
    page = browser().get(login).text
    assert 'href="/register?next=/app"' in page or 'href="/register?next=%2Fapp"' in page
