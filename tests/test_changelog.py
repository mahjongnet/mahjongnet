"""What was changed in a game is on its page, for everyone."""

import re

from test_admin import hand_of, turn_on
from test_casual import WIN, opened, send
from test_play import JS, Event
from test_play import WIN as WON

DRAW = {"winner": None, "discarder": None, "points": 0}


def log(page):
    """Its lines, without tags, the latest first."""
    part = page.split('<ol class="changes">')[1].split("</ol>")[0]
    return [" ".join(re.sub(r"<[^>]*>", " ", line).split()) for line in part.split("<li>")[1:]]


def test_casual_games(browser):
    admin, budi, guest = browser("boss"), browser("budi"), browser()
    path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"])
    send(budi, path, **WIN)
    assert "Nothing has been changed." in guest.get(path).text and log(guest.get(path).text) == []
    hand, revision = hand_of(budi.get(path).text)
    budi.post(f"{path}/hands/{hand}", json={"revision": revision, **DRAW}, headers=JS)
    [line] = log(guest.get(path).text)
    assert line.startswith("Hand 1 was corrected Before: budi") and "+210" in line and "After: Nobody won budi 0" in line and "budi · " in line
    budi.submit(f"{path}/seats", seat0="@budi", seat1="Ani", seat2="Pak Joko", seat3="Rina")
    budi.submit(f"{path}/end", ended="1")
    budi.submit(f"{path}/end")
    turn_on(admin)
    hand, revision = hand_of(budi.get(path).text)
    assert admin.post(f"{path}/hands/{hand}/remove", json={"revision": revision}, headers=JS).status_code == 200
    lines = log(guest.get(path).text)
    assert [line.split(" ")[0:4] for line in lines[1:4]] == [["The", "game", "was", "opened"], ["The", "game", "was", "ended"], ["The", "players", "or", "their"]]
    assert lines[0].startswith("A hand was removed") and "@boss (admin)" in lines[0] and len(lines) == 5
    assert "Before: budi, Ani, Pak Joko, Dewi After: budi, Ani, Pak Joko, Rina" in lines[3]


def test_new_names(browser):
    budi = browser("budi")
    path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"])
    send(budi, path, **WIN)
    player = re.search(r'<option value="(\d+)">Ani<', budi.get(path).text)[1]
    budi.submit(f"{path}/name", player=player, name="Anita")
    assert log(budi.get(path).text)[0].startswith("Ani is now called Anita")


def test_tournaments(browser):
    event, guest = Event(browser), browser()
    table, boss = event.table(), event.boss
    boss.post(f"{table}/hands", json={"id": "log-hand-1", **WON}, headers=JS)
    hand, revision = hand_of(boss.get(table).text)
    boss.post(f"{table}/hands/{hand}", json={"revision": revision, **DRAW}, headers=JS)
    boss.submit(f"{table}/done", done="1")
    boss.submit(f"{table}/done")
    boss.submit(f"{event.path}/round/1/close", sure="1")
    boss.submit(f"{event.path}/round/1/reopen")
    boss.submit(f"{event.path}/penalties", round="1", entry=str(event.entries()[0]), points="10", off="raw", reason="Late")
    boss.submit(f"{event.path}/settings", hands="6")
    here = log(guest.get(table).text)
    assert [line.split(" @")[0] for line in here[:4]] == ["Round 1 was opened again", "Round 1 was closed", "The table was opened again",
                                                          "The table was finished before all hands were played"]
    assert here[4].startswith("Hand 1 was corrected") and "@budi" in here[4] and len(here) == 5
    assert log(guest.get(event.table(2)).text) == here[:2]           # only what concerns that table
    assert f'{event.path}/changes"' in guest.get(event.path).text
    everything = log(guest.get(f"{event.path}/changes").text)
    assert len(everything) == 7 and "Hands in each round:" in everything[0] and "→ 6" in everything[0]
    assert "Penalty for" in everything[1] and "Late" in everything[1] and "Round 1, Table 1" in everything[-1]


def test_riichi_hands_with_their_fu(browser):
    budi = browser("budi")
    path = opened(budi, ["@budi", "Ani", "Pak Joko", "Dewi"], ruleset="riichi")
    hand = {"winner": 0, "discarder": 1, "riichi": [], "patterns": {"all-simples": 1}}
    assert send(budi, path, **hand, fu=30).status_code == 200
    kept, revision = hand_of(budi.get(path).text)
    assert budi.post(f"{path}/hands/{kept}", json={"revision": revision, **hand, "fu": 50}, headers=JS).status_code == 200
    [line] = log(budi.get(path).text)
    before, after = line.split("After:")
    assert "1 han, 30 fu" in before and "1 han, 50 fu" in after
