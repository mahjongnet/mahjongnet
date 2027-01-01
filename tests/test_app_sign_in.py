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


def test_new_people_get_to_the_app(browser):
    """Every way from logging in to signing up and back leads on to the app's page, also those at the top."""
    path = begin(Program(browser()), back="http://a.b/")["link"].removeprefix("http://testserver")
    for there in ("/app", path):
        page = browser().get(browser().get(there).headers["location"]).text
        ways = re.findall(r'href="(/(?:login|register)\?next=[^"]*)"', page)
        assert len(ways) >= 2 and all(way.endswith((f"={there}", f"={there.replace('/', '%2F')}")) for way in ways) and "An app wants" in page
        page = browser().get(next(way for way in ways if "register" in way)).text
        assert "An app wants" in page and all(way.endswith((f"={there}", f"={there.replace('/', '%2F')}")) for way in re.findall(r'href="(/(?:login|register)\?next=[^"]*)"', page))


def test_signing_in_with_one_tap(browser):
    b, app, home = browser("budi"), Program(browser()), "http://192.168.0.10:8034/"
    assert "sign-in-link" in app("GET", "")["features"] and "link" not in begin(app)
    asked = begin(app, back=home)
    path = asked["link"].removeprefix("http://testserver")
    assert re.fullmatch(r"/app/[\w-]{24}", path) and asked["secret"] not in path
    fetch = lambda status=200, **data: app("POST", "/sign-in/key", status, {"secret": asked["secret"], **data})
    login = browser().get(path).headers["location"]                      # log in or sign up first, and come back
    assert login.startswith("/login?next=") and path in browser().get(login).text
    page = b.get(path)
    assert "Global &lt;b&gt;Mahjong" in page.text and "<strong>192.168.0.10:8034</strong>" in page.text and "own network" in page.text and "@budi" in page.text and "Open casual games" in page.text
    assert page.headers["cache-control"] == "no-store"
    assert b.post(path, data={"answer": "allow"}).status_code == 403     # another site can't do it
    assert fetch() == {"status": "waiting"}
    done = b.submit(path, answer="allow").text
    proof = re.search(r'content="0;url=http://192\.168\.0\.10:8034/#allowed=([\w-]{43})"', done)[1]
    assert fetch() == fetch(proof="x") == fetch(proof="ü") == {"status": "waiting"}           # who sent somebody else their link gets nothing
    assert b.get(path).status_code == b.submit(path, answer="allow").status_code == 404
    assert Program(browser(), fetch(proof=proof)["key"])("GET", "/me")["key"]["access"] == "games"
    fetch(404, proof=proof)

    asked = begin(app, back="https://game.example.org/play?a=b", access="read")
    path = asked["link"].removeprefix("http://testserver")
    page = b.get(path).text
    assert "game.example.org" in page and "own network" not in page and "Open casual games" not in page
    assert 'url=https://game.example.org/play?a=b#refused"' in b.submit(path, answer="refuse").text and fetch() == {"status": "refused"}
    asked = begin(app, back=home)                                        # the code of the same request still works by itself
    b.submit("/app", code=asked["code"], answer="allow")
    assert fetch()["status"] == "allowed"


def test_addresses_to_come_back_to(browser, monkeypatch):
    b, app = browser("budi"), Program(browser())
    for wrong in ("javascript:alert(1)", "game.example.org", "ftp://a.b/", "http://", "http://a.b/#x", "http://app.mahyong.club@evil.example/", "http://a.b\\@c.d/", "http://a b/", "http://a.b:x/", "http://[1/", 'http://a.b/"', "http://mahjöng.example/", "http://a.b/\n"):
        app("POST", "/sign-in", 400, {"app": "A", "back": wrong})
    assert [apikeys.Asking("", "", "", 0, back=back).near for back in ("http://localhost:8034/", "http://127.0.0.1/", "http://[::1]:1/", "http://10.1.2.3/", "http://8.8.8.8/", "https://localhost.example/")] == ["device", "device", "device", "network", "", ""]
    monkeypatch.setattr(apikeys, "MOST", 1)
    key_of(b)
    path = begin(app, back="http://a.b/")["link"].removeprefix("http://testserver")
    page = b.submit(path, answer="allow").text
    assert "Delete one first" in page and "Cancel" in page and "http-equiv" not in page
