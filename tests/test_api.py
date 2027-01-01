"""The API for other programs, and the keys for it."""

import html
import re
from urllib.parse import parse_qs

from sqlalchemy import select

from conftest import PASSWORD
from mahjongnet import apikeys, ratelimit
from mahjongnet.db import SessionLocal
from mahjongnet.models import ApiKey, Entry, TableCode, Tournament, User
from test_play import WIN, event  # noqa: F401  (a fixture)
from test_riichi import draw, win

API = "/api/v1"


class Program:
    def __init__(self, browser, key=""):
        self.browser, self.headers = browser, {"Authorization": f"Bearer {key}"} if key else {}

    def __call__(self, method, path, status=200, data=None, **headers):
        answer = self.browser.request(method, API + path, json=data, headers={**self.headers, **headers})
        assert answer.status_code == status, answer.text
        assert "set-cookie" not in answer.headers and answer.headers["access-control-allow-origin"] == "*"
        self.last = answer
        return answer.json() if answer.content else None


def key_of(b, access="write"):
    return re.search(r'data-copy="(mjn_[^"]+)"', b.submit("/settings/keys", name="Score app", access=access).text)[1]


def seats(game):
    return [p["id"] for p in sorted((p for p in game["players"] if p["seat"] is not None), key=lambda p: p["seat"])]


FOUR = ["@budi", "@sari", "Joko", "Dewi"]


def test_keys(browser):
    b = browser("budi")
    assert "Apps and API keys" in b.get("/settings").text
    assert "Write what the key is for." in b.submit("/settings/keys", name=" ", access="write").text
    made = b.submit("/settings/keys", name="My <b>app", access="write")
    key = re.search(r'data-copy="(mjn_[^"]+)"', made.text)[1]
    assert made.headers["cache-control"] == "no-store" and "<svg" in made.text and "My &lt;b&gt;app" in made.text
    assert key not in b.get("/settings/keys").text and "Never used" in b.get("/settings/keys").text
    said = apikeys.link(key)
    assert said.startswith("mahjongnet://connect#") and parse_qs(said.partition("#")[2]) == {"server": ["http://testserver"], "key": [key]}
    assert f'data-copy="{html.escape(said)}"' in made.text and 'data-copy="http://testserver"' in made.text
    with SessionLocal() as db:
        kept = db.scalar(select(ApiKey))
        assert key not in (kept.hash, kept.name) and len(kept.hash) == 64
        number = kept.id
    ask = Program(browser(), key)
    assert ask("GET", "/me")["username"] == "budi" and ask.last.json()["key"] == {"name": "My <b>app", "may_write": True, "access": "write"}
    assert "Never used" not in b.get("/settings/keys").text
    browser("sari").submit(f"/settings/keys/{number}/delete")        # not hers
    ask("GET", "/me")
    b.submit(f"/settings/keys/{number}/delete")
    assert "doesn't work" in ask("GET", "/me", 401)["error"] and ask.last.headers["www-authenticate"] == "Bearer"
    other = Program(browser(), key_of(b))
    other("GET", "/me")
    b.submit("/settings/password", old=PASSWORD, new="green dragon 14")
    other("GET", "/me", 401)
    assert "Your keys" not in b.get("/settings/keys").text
    last = Program(browser(), key_of(b))
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "budi")).suspended = True
        db.commit()
    last("GET", "/me", 401)


def test_cookies_mean_nothing(browser):
    b = browser("budi")
    ask = Program(b)                                                 # logged in on the website, but without a key
    assert "API key" in ask("GET", "/me", 401)["error"]
    ask("POST", "/games", 401, {"players": FOUR, "ruleset": "zung-jung"})
    assert "/api/" not in b.get("/settings").text


def test_only_reading(browser):
    b, _ = browser("budi"), browser("sari")
    ask = Program(browser(), key_of(b, "read"))
    assert ask("GET", "/me")["key"]["may_write"] is False
    assert ask("POST", "/games", 403, {"players": FOUR, "ruleset": "zung-jung"})["error"] == "This key can only read."


def test_a_casual_game(browser):
    b, sari = browser("budi"), browser("sari")
    ask, hers, public = Program(browser(), key_of(b)), Program(browser(), key_of(sari)), Program(browser())
    game = ask("POST", "/games", 201, {"players": FOUR, "ruleset": "zung-jung", "options": {"minimum": "5"}})
    path = f"/games/{game['code']}"
    assert game["owner"]["username"] == "budi" and game["options"]["minimum"] == 5 and game["can_edit"] and game["next"] == {"deals": 0}
    assert [p["username"] for p in game["players"]] == ["budi", "sari", None, None]
    hand = {"id": "program-hand-1", "seats": seats(game), **WIN}
    first = ask("POST", f"{path}/hands", 200, hand)
    assert (first["value"], first["changes"]) == (70, [210, -160, -25, -25]) and ask("POST", f"{path}/hands", 200, hand) == first
    hers("POST", f"{path}/hands", 403, hand | {"id": "program-hand-2"})
    hers("PUT", f"{path}/hands/{first['id']}", 403, {"revision": 1, **WIN})
    hers("DELETE", f"{path}/hands/{first['id']}?revision=1", 403)
    assert not public("GET", path)["can_edit"] and public.last.json()["scores"][0] == {"player": seats(game)[0], "rank": 1, "points": 210, "hands": 1}
    tag = public.last.headers["etag"]
    assert public("GET", path, 304, **{"If-None-Match": tag}) is None
    ask("GET", path, 200, **{"If-None-Match": tag})                  # it says that they can edit
    changed = ask("PUT", f"{path}/hands/{first['id']}", 200, {"revision": 1, "winner": 1, "discarder": None, "patterns": {"all-triplets": 1}})
    assert changed["revision"] == 2 and changed["changes"][1] > 0
    ask("PUT", f"{path}/hands/{first['id']}", 409, {"revision": 1, **WIN})
    assert public("GET", path, 200, **{"If-None-Match": tag})["hands"][0]["result"]["winner"] == 1
    ask("DELETE", f"{path}/hands/{first['id']}?revision=2", 204)
    assert ask("GET", path)["hands"] == []
    assert [p["name"] for p in ask("POST", f"{path}/seats", 200, {"players": ["Rina", "@sari", "Joko", "Dewi"]})["players"] if p["seat"] == 0] == ["Rina"]
    assert ask("POST", f"{path}/end")["ended_at"] and not ask.last.json()["can_edit"]
    assert ask("POST", f"{path}/reopen")["ended_at"] is None
    assert len(ask("GET", "/me/games")["games"]) == 1 and len(public("GET", "/now")["games"]) == 1


def test_mistakes(browser):
    b, _ = browser("budi"), browser("sari")
    ask = Program(browser(), key_of(b))
    for wrong in ({"ruleset": "riichi"}, {"players": FOUR[:3], "ruleset": "riichi"}, {"players": FOUR, "ruleset": "x"}, {"players": FOUR, "ruleset": "mcr", "options": {"uma": "none"}},
                  {"players": FOUR, "ruleset": "riichi", "options": {"uma": "1"}}, {"players": FOUR, "ruleset": "riichi", "club": "nowhere"}, {"players": FOUR, "ruleset": "riichi", "what": 1}, [1]):
        assert ask("POST", "/games", 400, wrong)["error"], wrong
    ask("GET", "/games/nothing", 404)
    ask("GET", "/nothing", 404)
    ask("GET", "/tournaments/999999999999999999999999", 404)
    ask("DELETE", "/me", 405)
    assert ask("GET", "/nothing", 404, **{"Accept-Language": "id"})["error"] != ask("GET", "/nothing", 404)["error"]
    game = ask("POST", "/games", 201, {"players": FOUR, "ruleset": "zung-jung"})
    ask("POST", f"/games/{game['code']}/hands", 400, {"id": "short", "seats": seats(game), **WIN})
    ask("POST", f"/games/{game['code']}/hands", 400, {"id": "program-hand-1", "seats": seats(game), "winner": 0, "discarder": 0, "points": 70})
    assert browser().options(f"{API}/games").status_code == 204


def test_riichi(browser):
    b, _ = browser("budi"), browser("sari")
    ask = Program(browser(), key_of(b))
    game = ask("POST", "/games", 201, {"players": FOUR, "ruleset": "riichi", "length": "east", "endings": ["below"], "options": {"red_fives": "yes"}})
    for n, hand in enumerate((draw([0], [0]), win(1, 2, riichi=[1]))):
        ask("POST", f"/games/{game['code']}/hands", 200, {"id": f"program-hand-{n}", "seats": seats(game), **hand})
    found = ask("GET", f"/games/{game['code']}")
    assert found["start_points"] == 25000 and found["length"] == "east" and found["endings"] == ["below"] and found["over"] is None and found["hands"][1]["state"]["deals"] == 0 and len(found["hands"]) == 2


def test_reading(event):  # noqa: F811
    boss, ask = event.boss, Program(event.browser())
    with SessionLocal() as db:
        t = db.get(Tournament, 1)
        club = t.club.name
        db.get(Entry, t.entries[0].id).user_id = db.scalar(select(User.id).where(User.username == "budi"))
        db.commit()
    boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"})
    found = ask("GET", "/tournaments/1")
    assert found["round_open"] == 1 and len(found["entries"]) == 8 and found["rounds"][0]["tables"][0]["hands_played"] == 1 and found["role"] is None and len(found["leaderboard"]) == 8
    ask("GET", "/tournaments/1", 304, **{"If-None-Match": ask.last.headers["etag"]})
    boss.submit(f"{event.path}/round/1/close", sure="1")
    boss.submit(f"{event.path}/finish", done="1")
    assert ask("GET", "/log")["records"][0]["id"] == 1 and ask("GET", "/leaderboard")["lines"][0]["total"] == 210
    assert ask("GET", "/tournaments?finished=true")["tournaments"][0]["id"] == 1 and ask("GET", "/tournaments?finished=false")["tournaments"] == []
    assert ask("GET", f"/leaderboard?club={club}")["lines"] and ask("GET", f"/clubs/{club}")["people"][0]["username"] == "budi" and ask("GET", "/clubs")["clubs"]
    ask("GET", "/leaderboard?club=nowhere", 404)
    assert ask("GET", "/people/budi")["name"] == "budi" and "rulesets" in ask("GET", "/people/budi/statistics") and "records" in ask("GET", "/people/budi/games")
    about = ask("GET", "")
    assert len(about["rulesets"]) == 9 and len(about["tournament_rulesets"]) == 4
    for ruleset in about["rulesets"]:
        rules = ask("GET", f"/rulesets/{ruleset}")
        assert set(rules["rules"]["patterns"]) <= set(rules["names"]) and len(rules["tiles"]) == (34 if ruleset in about["tournament_rulesets"] else 0)
    ask("GET", "/rulesets/x", 404)
    paths = ask("GET", "/openapi.json")["paths"]
    assert f"{API}/games/{{code}}/hands" in paths and all(path.startswith(API) for path in paths)
    private = str([ask("GET", path) for path in ("/people/budi", f"/clubs/{club}", "/tournaments/1")])
    assert "password" not in private and "hash" not in private and "private_key" not in private


def test_tables(event):  # noqa: F811
    referee, player = Program(event.browser(), key_of(event.boss)), Program(event.browser(), key_of(event.browser("sari")))
    at = "/tournaments/1/rounds/1/tables/1"
    assert referee("GET", at)["can_edit"] and not player("GET", at)["can_edit"]
    hand = referee("POST", f"{at}/hands", 200, {"id": "program-hand-1", **WIN})
    assert referee("GET", at)["hands"][0]["id"] == hand["id"]
    player("POST", f"{at}/hands", 403, {"id": "program-hand-2", **WIN})
    event.boss.get(f"{event.path}/codes")                            # that makes the codes
    with SessionLocal() as db:
        code = db.scalar(select(TableCode.code).where(TableCode.number == 1))
    entry = player("GET", f"/tables/{code}")["seats"][2]["entry"]
    player("POST", f"/tables/{code}/claim", 400, {"entry": 999})
    Program(event.browser())("POST", f"/tables/{code}/claim", 401, {"entry": entry})
    key = {"X-Scorer-Key": player("POST", f"/tables/{code}/claim", 200, {"entry": entry})["scorer_key"]}
    referee("POST", f"/tables/{code}/claim", 409, {"entry": entry})  # there's one already
    assert player("GET", at, **key)["can_edit"] and player("GET", at)["scorer"] == entry
    player("POST", f"{at}/hands", 200, {"id": "program-hand-2", **WIN}, **key)
    player("POST", "/tournaments/1/rounds/1/tables/2/hands", 403, {"id": "program-hand-3", **WIN}, **key)
    player("DELETE", f"{at}/hands/{hand['id']}?revision=1", 204, **key)
    assert player("POST", f"{at}/done", 200, **key)["done"]
    player("GET", "/tables/nothing", 404)
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    player("GET", f"/tables/{code}", 409)


def test_admins_have_no_powers_here(browser):
    b, sari = browser("budi"), browser("sari")                       # the first account is the admin's
    b.submit("/admin", password=PASSWORD, next="/")
    game = Program(browser(), key_of(sari))("POST", "/games", 201, {"players": FOUR, "ruleset": "zung-jung"})
    Program(b, key_of(b))("POST", f"/games/{game['code']}/hands", 403, {"id": "program-hand-1", "seats": seats(game), **WIN})


def test_too_many(browser, monkeypatch):
    monkeypatch.setattr(ratelimit.api_address, "limit", 3)
    ask = Program(browser())
    for _ in range(3):
        ask("GET", "")
    ask("GET", "", 429)
    assert int(ask.last.headers["retry-after"]) > 0


def test_bots_dont_count(browser):
    b, _ = browser("budi"), browser("sari")
    ask, public = Program(browser(), key_of(b)), Program(browser())
    assert "bots" in public("GET", "")["features"]
    played = {"players": ["@budi", "Bot Ani", "@sari", "Bot Dewi"], "ruleset": "zung-jung"}
    for wrong in ([0], [4], [-1], ["x"]):                            # an account can't be a bot
        ask("POST", "/games", 400, played | {"bots": wrong})
    game = ask("POST", "/games", 201, played | {"bots": [1, 3], "draw": "all"})
    path = f"/games/{game['code']}"
    assert {p["name"] for p in game["players"] if p["bot"]} == {"Bot Ani", "Bot Dewi"}
    ask("POST", f"{path}/hands", 200, {"id": "program-hand-1", "seats": seats(game), **WIN})
    assert public("GET", "/now")["games"] == []
    assert {p["name"] for p in ask("POST", f"{path}/seats", 200, {"players": ["Bot Dewi", "@budi", "Joko", "Bot Ani"]})["players"] if p["bot"]} == {"Bot Ani", "Bot Dewi"}
    ask("POST", f"{path}/end")
    assert public("GET", "/log")["records"] == [] and public("GET", "/leaderboard?ruleset=zung-jung")["lines"] == []
    assert public("GET", "/people/budi/statistics")["hands"] == 0 and public("GET", "/people/budi/games")["records"] == []
    assert len(ask("GET", "/me/games")["games"]) == 1 and public("GET", path)["hands_played"] == 1
    page = b.get(f"/play/{game['code']}").text
    assert page.count('<span class="mark">Bot</span>') >= 2 and "doesn&#39;t count" in page
    assert "Bot Ani" not in b.get("/play/guests").text and "The same four" not in b.get("/play/new").text
    person = ask("POST", "/games", 201, {"players": FOUR, "ruleset": "zung-jung"})                                # without any, all is as before
    ask("POST", f"/games/{person['code']}/hands", 200, {"id": "program-hand-2", "seats": seats(person), **WIN})
    ask("POST", f"/games/{person['code']}/end")
    assert len(public("GET", "/log")["records"]) == 1 and len(public("GET", "/leaderboard?ruleset=zung-jung")["lines"]) == 4


def test_language(browser):
    """The one in which they use the website, whatever their app asks for."""
    b = browser("budi")
    ask, public = Program(browser(), key_of(b)), Program(browser())
    assert ask("GET", "/me")["language"] == "en" and "language" in public("GET", "")["features"]
    b.submit("/language", code="id")
    assert ask("GET", "/me", **{"Accept-Language": "en"})["language"] == "id"
    b.submit("/language", code="xx")
    assert ask("GET", "/me")["language"] == "id" and "language" not in public("GET", "/people/budi")
    with SessionLocal() as db:                                       # as after the update
        db.scalar(select(User)).language = ""
        db.commit()
    assert ask("GET", "/me")["language"] is None
    b.get("/")
    assert ask("GET", "/me")["language"] == "id"
    # Without having chosen one, it's what their browser asks for.
    sari = browser("sari")
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "sari")).language = ""
        db.commit()
    sari.get("/", headers={"accept-language": "id"})
    with SessionLocal() as db:
        assert db.scalar(select(User.language).where(User.username == "sari")) == "id"
