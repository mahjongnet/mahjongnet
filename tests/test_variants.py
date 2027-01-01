"""Hong Kong, Sichuan, Taiwan, Filipino and American mahjong, which only casual games have."""

import json
import random
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet import lang, tournaments
from mahjongnet.errors import ScoreError, ServiceError
from mahjongnet.scoring import deals, variants
from mahjongnet.scoring.variants import AMERICAN, FILIPINO, GAMES, HONG_KONG, SICHUAN, TAIWAN, Flowers, Options

from test_casual import last, opened, send
from test_play import JS
from test_web import a_club

STATIC = Path(mahjongnet.__file__).parent / "static"


def scored(game, data, state=None, options=None):
    result = game.read(data)
    value, changes = game.score(result, options or game.Options(), state or game.start)
    return value, changes, result


def refused(game, data, state=None, options=None):
    with pytest.raises(ScoreError) as e:
        scored(game, data, state, options)
    return e.value.message


def test_hong_kong():
    assert scored(HONG_KONG, {"winner": 1, "discarder": 2, "fan": 4})[:2] == (16, [0, 16, -16, 0])
    value, changes, result = scored(HONG_KONG, {"winner": 1, "discarder": None, "patterns": {"mixed-terminals": 1, "dragon": 2}})
    assert result["patterns"] == {"all-pung": 1, "mixed-terminals": 1, "dragon": 2, "zimo": 1} and (value, changes) == (48, [-24, 72, -24, -24])
    assert scored(HONG_KONG, {"winner": 0, "discarder": None, "patterns": {"orphans": 1}})[0::2] == (128, {"winner": 0, "discarder": None, "patterns": {"orphans": 1}})
    assert scored(HONG_KONG, {"winner": 1, "discarder": None, "fan": 6, "liable": 3})[1] == [0, 48, 0, -48]
    assert scored(HONG_KONG, {"winner": 1, "discarder": 0, "patterns": {"pure-flush": 1, "all-pung": 1, "concealed": 1}})[0] == 128
    assert "3 fan" in refused(HONG_KONG, {"winner": 1, "discarder": 2, "patterns": {"all-chow": 1}}) and "3 fan" in refused(HONG_KONG, {"winner": 1, "discarder": 2, "fan": 2})
    for patterns in ({"all-chow": 1, "all-pung": 1}, {"orphans": 1, "half-flush": 1}, {"little-winds": 1, "seat-wind": 1}, {"dragon": 3}, {"chess": 1}, {"heaven": 1}, {"flower-set": 2, "dragon": 1}):
        refused(HONG_KONG, {"winner": 1, "discarder": None, "patterns": patterns})
    assert scored(HONG_KONG, {"winner": 1, "discarder": 2, "patterns": {"flower-set": 1, "own-flower": 1}}, options=Flowers("yes"))[0] == 8
    refused(HONG_KONG, {"winner": 1, "discarder": 2, "patterns": {"flower-set": 2, "own-flower": 1}}, options=Flowers("yes"))


def test_taiwan():
    assert scored(TAIWAN, {"winner": 1, "discarder": 2, "tai": 0})[:2] == (3, [0, 3, -3, 0])
    assert scored(TAIWAN, {"winner": 1, "discarder": None, "patterns": {"closed": 1}}, {"deals": 4, "repeats": 2})[:2] == (6, [-11, 23, -6, -6])
    assert scored(TAIWAN, {"winner": 0, "discarder": 2, "tai": 7}, {"deals": 0, "repeats": 2})[:2] == (10, [15, 0, -15, 0])
    assert scored(TAIWAN, {"winner": 0, "discarder": None, "patterns": {"heaven": 1, "flower-set": 1}})[2]["patterns"] == {"heaven": 1, "flower-set": 1}
    refused(TAIWAN, {"winner": 0, "discarder": None, "patterns": {"earth": 1}})
    assert scored(TAIWAN, {"winner": 1, "discarder": None, "patterns": {"five-concealed": 1, "all-honors": 1}})[2]["patterns"] == {"zimo": 1, "five-concealed": 1, "all-honors": 1}


def test_filipino():
    assert scored(FILIPINO, {"winner": 1, "discarder": 2, "patterns": {"all-down": 1}})[:2] == (6, [-6, 24, -12, -6])
    assert scored(FILIPINO, {"winner": 1, "discarder": None, "points": 5, "at_once": [2, 0, 0, 1]})[:2] == (5, [-10 + 6 - 1, 30 - 3, -10 - 3, -10 - 2 + 3])
    assert scored(FILIPINO, {"winner": None, "at_once": [0, 3, 0, 0]})[:2] == (0, [-3, 9, -3, -3])
    assert scored(FILIPINO, {"winner": 0, "discarder": None, "patterns": {"bisaklat": 1}})[2]["patterns"] == {"win": 1, "all-up": 1, "before-fifth": 1, "bisaklat": 1}
    refused(FILIPINO, {"winner": 1, "discarder": 2, "points": 3})


def test_american():
    assert scored(AMERICAN, {"winner": 1, "discarder": 2, "patterns": {"card-7": 1, "no-joker": 1}})[:2] == (80, [-80, 320, -160, -80])
    assert scored(AMERICAN, {"winner": 1, "discarder": None, "points": 25})[:2] == (25, [-50, 150, -50, -50])
    assert AMERICAN.points_of({"card-7": 1, "no-joker": 1}) == {"card-7": 40, "no-joker": 40}
    for patterns in ({}, {"no-joker": 1}, {"card-1": 1, "card-2": 1}, {"card-11": 1, "no-joker": 1}):
        refused(AMERICAN, {"winner": 1, "discarder": 2, "patterns": patterns})


def test_sichuan_goes_on_until_three_have_won():
    results = [{"winner": 2, "discarder": None, "patterns": {"one-suit": 1}, "paid_kongs": [{"seat": 0, "kind": "concealed"}, {"seat": 1, "kind": "discard", "from": 2}]},
               {"winner": 0, "discarder": 1, "fan": 9, "paid_kongs": [{"seat": 1, "kind": "added"}]},
               {"winner": None, "ready": [0, 0, 0, 4]}]
    state, found = SICHUAN.start, []
    for data in results:
        value, changes, result = scored(SICHUAN, data, state)
        state = SICHUAN.after(state, result)
        found.append((value, changes))
        assert sum(changes) == 0
    assert found[0] == (4, [6 - 5, -2 + 2 - 5, -2 - 2 + 15, -2 - 5])
    assert found[1] == (16, [16 - 1, -16 + 2, 0, -1])                # whoever has won pays nothing more
    assert found[2] == (0, [1, -4 - 2 - 2, 2, 4 + 1])                # the second wasn't ready, and gives back two kongs, also to those who have won
    assert state == SICHUAN.start | {"deals": 2}                     # who won first
    gone = SICHUAN.after(SICHUAN.start, {"winner": 2, "discarder": 1})
    for data in ({"winner": 2, "discarder": 1, "fan": 1}, {"winner": 1, "discarder": 2, "fan": 1}, {"winner": None, "ready": [0, 0, 1, 0]}, {"winner": None, "pigs": [2]},
                 {"winner": 0, "discarder": 3, "same_tile": True, "fan": 0}, {"winner": None, "paid_kongs": [{"seat": 2, "kind": "added"}]}):
        refused(SICHUAN, data, gone)
    two = SICHUAN.after(gone, {"winner": 0, "discarder": 1, "same_tile": True})
    assert SICHUAN.after(two, {"winner": 1, "discarder": None})["deals"] == 1 and two["out"] == [2, 0]                             # then whoever threw it
    assert scored(SICHUAN, {"winner": None, "pigs": [3], "ready": [1, 0, 0, 0]})[1] == [16 + 1 + 1, 16 - 1, 16 - 1, -48]
    assert scored(SICHUAN, {"winner": None})[1] == [0] * 4


def test_who_deals():
    def dealt(ruleset, winners):
        return [state["deals"] for state in deals.states(ruleset, [{"winner": n, "discarder": None} for n in winners])]
    assert dealt("hong-kong", [0, 0, None, 1, 0]) == [0, 0, 0, 1, 1, 2] and dealt("taiwan", [0, None, 1, None]) == [0, 0, 0, 1, 1]
    assert dealt("filipino", [None, 2]) == [0, 0, 1] and dealt("american", [0, None]) == [0, 1, 2]
    assert deals.states("taiwan", [{"winner": None}, {"winner": 0}, {"winner": 3}])[2:] == [{"deals": 0, "repeats": 2}, {"deals": 1, "repeats": 0}]


@pytest.mark.parametrize("data", [
    {"winner": 1, "discarder": 1, "fan": 1}, {"winner": 4, "discarder": 1, "fan": 1}, {"winner": 1, "discarder": 2}, {"winner": 1, "discarder": 2, "fan": 1, "patterns": {}}, {"winner": True, "discarder": 2, "fan": 1},
    {"winner": 1, "discarder": 2, "points": 4}, {"winner": 1, "discarder": 2, "fan": "3"}, {"winner": None, "ready": [0, 3, 0, 0]}, {"winner": None, "ready": [1, 0, 0, 0], "pigs": [0]}, {"winner": None, "pigs": [None]}, {"winner": None, "pigs": 3},
    {"winner": 1, "discarder": None, "fan": 1, "same_tile": True}, {"winner": None, "paid_kongs": [{"seat": 0, "kind": "discard"}]}, {"winner": None, "paid_kongs": [{"seat": 0, "kind": "discard", "from": 0}]},
    {"winner": None, "paid_kongs": [{"seat": 0, "kind": "gold"}]}, {"winner": None, "paid_kongs": [{"seat": 0, "kind": "added"}] * 5}, {"winner": None, "paid_kongs": 1}, {"winner": 1, "discarder": 2, "fan": -1}])
def test_nonsense_is_refused(data):
    refused(SICHUAN, data)


def test_more_nonsense():
    refused(FILIPINO, {"winner": None, "at_once": [99, 0, 0, 0]})
    refused(HONG_KONG, {"winner": 1, "discarder": 2, "fan": 3, "liable": 3})
    refused(HONG_KONG, {"winner": 1, "discarder": None, "fan": 3, "liable": 1})
    refused(HONG_KONG, {"winner": 1, "discarder": None, "patterns": {"dragon": 0, "pure-flush": 1}})


@pytest.mark.parametrize("game", GAMES.values(), ids=GAMES)
def test_patterns_are_consistent(game):
    for key, p in game.PATTERNS.items():
        assert set(p.adds.split()) <= set(game.PATTERNS) and not set(p.adds.split()) & game.CLASHES[key]
        assert p.without == "*" or set(p.without.split()) <= set(game.PATTERNS), key
    for code in lang.catalogs():
        with lang.using(code):
            assert len({lang.tr(p.name) for p in game.PATTERNS.values()}) == len(game.PATTERNS)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("game", GAMES.values(), ids=GAMES)
def test_phone_agrees(game):
    """Random hands, one after another, as both work them out. Those that the server refuses for their patterns can't be chosen on the phone."""
    chance, options, asked, expected = random.Random(5), Flowers("yes") if game is HONG_KONG else Options(), [], []
    keys = [p.key for p in game.PATTERNS.values() if not p.auto]
    state = game.start
    for _ in range(6000):
        winner = chance.choice([None, 0, 1, 2, 3, 0, 1, 2, 3])
        data = {"winner": winner, "discarder": None if winner is None else chance.choice([None, *(n for n in range(4) if n != winner)])}
        if winner is not None:
            if chance.random() < .7:
                data["patterns"] = {key: chance.randint(1, game.PATTERNS[key].most) for key in chance.sample(keys, chance.choice([1, 1, 2, 3]))}
            else:
                data[game.unit] = chance.randint(0, 30)
        if game is HONG_KONG and winner is not None and data["discarder"] is None and chance.random() < .2:
            data["liable"] = (winner + 1) % 4
        if game is FILIPINO:
            data["at_once"] = [chance.choice([0, 0, 1, 2]) for _ in range(4)]
        if game is SICHUAN:
            data["paid_kongs"] = [{"seat": n, "kind": "discard", "from": (n + chance.randint(1, 3)) % 4} if kind == "discard" else {"seat": n, "kind": kind}
                                  for n in range(4) if (kind := chance.choice(["", "", *variants.KONGS]))]
            if winner is None:
                data |= {"ready": (ready := [chance.choice(variants.READY[:3]) for _ in range(4)]), "pigs": [n for n in range(4) if not ready[n] and chance.random() < .3]}
            elif data["discarder"] is not None and data["discarder"] == state.get("discarder"):
                data["same_tile"] = True
        if gone := set(state.get("out", ())):                        # mostly people who still play
            data["paid_kongs"] = [kong for kong in data["paid_kongs"] if not {kong["seat"], kong.get("from")} & gone]
            if winner is None:
                data |= {"ready": [0 if n in gone else worth for n, worth in enumerate(data["ready"])], "pigs": [n for n in data["pigs"] if n not in gone]}
        try:
            value, changes, result = scored(game, data, state, options)
        except variants.OrderError:
            continue
        except ScoreError as e:
            if "East" not in e.message and "needs a" not in e.message:
                asked.append([data, state])
                expected.append(None)
            continue
        after = game.after(state, result)
        asked.append([data, state])
        expected.append([value, changes, result.get("patterns"), after])
        state = after
    script = """
      const rules = JSON.parse(process.argv[2]), V = require(process.argv[1]); let text = "";
      process.stdin.on("data", part => text += part).on("end", () => console.log(JSON.stringify(JSON.parse(text).map(([now, state]) => {
        const self = now.discarder === null; let patterns = null, points = 0;
        if (now.winner !== null && now.patterns) {
          let chosen = {};
          for (const [key, n] of Object.entries(now.patterns)) { if (!V.allowed(rules, chosen, key, n)) return null; chosen = {...chosen, [key]: n}; }
          patterns = V.complete(rules, now.patterns, self); points = V.value(rules, now.patterns, self).points;
          if (rules.key === "american" && !Object.keys(patterns).some(key => key !== "no-joker")) return null;
        } else if (now.winner !== null) points = V.worth(rules, now[rules.unit]);
        if (points === null) return null;
        return [points, V.settle(rules, now, points, state), patterns, V.after(rules, state, now)];
      }))));"""
    done = subprocess.run([shutil.which("node"), "-e", script, str(STATIC / "variants.js"), json.dumps(game.for_page(options))], input=json.dumps(asked), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    found = json.loads(done.stdout)
    assert len(found) > 400 and sum(one is not None for one in expected) > 100
    for (data, before), phone, server in zip(asked, found, expected):
        assert phone == server, (data, before)


# ---- in games -------------------------------------------------------------------------------------


@pytest.mark.parametrize("ruleset", GAMES)
@pytest.mark.parametrize("language", ["en", "id"])
def test_a_game(browser, ruleset, language):
    browser("sari")
    b = browser("budi")
    b.submit("/language", code=language)
    page = b.get("/play/new").text
    more = re.search(r'<details class="more"><summary>(More rulesets|Jenis aturan lainnya)</summary>.*?</details>', page, re.S)[0]
    assert f'value="{ruleset}"' in more and page.count(f'value="{ruleset}"') == 1 and 'value="mcr"' not in more
    path = opened(b, ruleset=ruleset)
    page = b.get(path).text
    assert "variants.js" in page and "impossible" not in page and 'value="tiles"' not in page and f"/patterns/{ruleset}" in page
    first = {"american": "card-7", "hong-kong": "big-dragons", "sichuan": "one-suit", "taiwan": "big-dragons", "filipino": "escalera"}[ruleset]
    assert f'value="{first}"' in page and "flower-set" not in page.split('id="score-data"')[0] or ruleset == "taiwan"
    assert send(b, path, 1, winner=0, discarder=1, patterns={first: 1}).status_code == 200
    assert send(b, path, 2, winner=None).status_code == 200
    assert send(b, path, 3, winner=1, discarder=None, **{GAMES[ruleset].unit: 4}).status_code == 200
    page = b.get(path).text
    with lang.using(language):
        assert lang.tr(GAMES[ruleset].PATTERNS[first].name) in page.split('id="hands"')[1]
        assert lang.tr(variants.NAMES[ruleset]) in page
    hand, revision = last()
    assert b.post(f"{path}/hands/{hand}", json={"revision": revision, "winner": None}, headers=JS).status_code == 200
    b.submit(f"{path}/end", ended="1")
    for address in (path, "/log", "/leaderboard", f"/leaderboard?rules={ruleset}", "/hall-of-fame", "/u/budi/statistics", "/u/budi/collection", "/u/budi", f"/patterns/{ruleset}", "/play/new?again=1"):
        assert b.get(address).status_code == 200, address
    assert re.search(r'<details class="more" open><summary>(More rulesets|Jenis aturan lainnya)', b.get("/play/new").text)            # the next table starts with the same


def test_flowers_in_hong_kong(browser):
    browser("sari")
    b = browser("budi")
    path = opened(b, ruleset="hong-kong", flowers="yes")
    page = b.get(path).text
    assert 'value="eight-flowers"' in page and "with flowers" in page
    assert send(b, path, winner=0, discarder=None, patterns={"eight-flowers": 1}).json()["value"] == 128


def test_correcting_in_sichuan(browser):
    browser("sari")
    b = browser("budi")
    path = opened(b, ruleset="sichuan")
    assert send(b, path, 1, winner=2, discarder=1, fan=1).status_code == 200
    first = last()
    assert "Pak Joko won already" in b.get(path).text
    assert send(b, path, 2, winner=2, discarder=1, fan=1).status_code == 400
    assert send(b, path, 2, winner=0, discarder=1, fan=1).status_code == 200
    answer = b.post(f"{path}/hands/{first[0]}", json={"revision": first[1], "winner": 0, "discarder": 1, "fan": 1}, headers=JS)
    assert answer.status_code == 400 and "later hand" in answer.text
    assert b.post(f"{path}/hands/{first[0]}", json={"revision": first[1], "winner": 3, "discarder": None, "fan": 1}, headers=JS).status_code == 200


def test_not_for_tournaments_and_tools(browser):
    b = browser("budi")
    club = a_club(b)
    for ruleset in GAMES:
        assert f'value="{ruleset}"' not in b.get(f"{club}/new").text
        with pytest.raises(ServiceError):
            tournaments.read_choices({"ruleset": ruleset})
        assert tournaments.read_choices({"ruleset": ruleset}, casual=True)["ruleset"] == ruleset
        assert b.get(f"/tools/calculator/{ruleset}").status_code == 404
