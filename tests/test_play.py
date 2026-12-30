import json
import shutil
import subprocess
import re

from pathlib import Path

import pytest

import mahjongnet
from sqlalchemy import select

from mahjongnet import play
from mahjongnet.db import SessionLocal
from mahjongnet.models import AdminNote, Entry, GameTable, Hand, Seat, TableCode, Tournament
from test_web import a_club, a_tournament

JS = {"x-mahjongnet": "1"}
WIN = {"winner": 0, "discarder": 1, "points": 70}                    # +210 −160 −25 −25


class Event:
    """A tournament whose first round has started."""

    def __init__(self, browser, players=8, **rules):
        browser("admin1")
        self.browser, self.boss = browser, browser("budi")
        a_club(self.boss)
        self.path = a_tournament(self.boss, players, **rules)
        self.start(1)
        self.boss.get(f"{self.path}/codes")
        with SessionLocal() as db:
            self.codes = {c.number: c.code for c in db.scalars(select(TableCode))}

    def start(self, n):
        self.boss.submit(f"{self.path}/round/{n}/draw", seating="random")
        assert self.boss.submit(f"{self.path}/round/{n}/start").status_code == 303

    def table(self, m=1, n=1):
        return f"{self.path}/round/{n}/table/{m}"

    def scan(self, m=1):
        b = self.browser()
        assert b.get(f"/t/{self.codes[m]}").headers["location"].endswith(f"/table/{m}")
        return b

    def entries(self, m=1):
        with SessionLocal() as db:
            return [s.entry_id for s in db.scalars(select(Seat).where(Seat.table == m).order_by(Seat.round_id, Seat.seat))][:4]

    def scorer(self, m=1):
        b = self.scan(m)
        assert b.submit(f"{self.table(m)}/claim", entry=self.entries(m)[0]).status_code == 303
        return b


@pytest.fixture
def event(browser):
    return Event(browser)


def send(b, table, n=1, **result):
    return b.post(f"{table}/hands", json={"id": f"phone-hand-{n}", **result}, headers=JS)


def points(m=1):
    with SessionLocal() as db:
        return [s.points for s in db.scalars(select(Seat).where(Seat.table == m).order_by(Seat.seat))]


def hands():
    with SessionLocal() as db:
        return [(h.id, h.revision, h.value, h.removed) for h in db.scalars(select(Hand).order_by(Hand.id))]


# ---- who may enter scores

def test_becoming_the_scorer(event):
    b, other, stranger = event.scan(), event.scan(), event.browser()
    entry = event.entries()[2]
    assert "Who are you?" in b.get(event.table()).text and "Who are you?" not in stranger.get(event.table()).text
    assert stranger.submit(f"{event.table()}/claim", entry=entry).status_code == 403
    assert b.submit(f"{event.table()}/claim", entry=event.entries(2)[0]).status_code == 400          # they sit elsewhere
    assert send(b, event.table(), **WIN).status_code == 403
    b.submit(f"{event.table()}/claim", entry=entry)
    assert other.submit(f"{event.table()}/claim", entry=entry).status_code == 409
    assert send(b, event.table(), **WIN).json() == {"value": 70, "changes": [210, -160, -25, -25]}
    for nobody in (other, stranger):
        assert send(nobody, event.table(), 2, **WIN).status_code == 403
        assert 'id="score"' not in nobody.get(event.table()).text
    assert send(b, event.table(2), 2, **WIN).status_code == 403      # only their own table
    assert 'id="score"' in b.get(event.table()).text


def test_handing_the_role_over(event):
    b, other = event.scorer(), event.scan()
    assert other.submit(f"{event.table()}/release").status_code == 403
    event.boss.submit(f"{event.table()}/release")
    assert send(b, event.table(), **WIN).status_code == 403
    other.submit(f"{event.table()}/claim", entry=event.entries()[1])
    assert send(other, event.table(), **WIN).status_code == 200


def test_logging_in_keeps_the_role(event):
    from conftest import PASSWORD
    b = event.scorer()
    b.submit("/register", username="sari", password=PASSWORD)
    assert send(b, event.table(), **WIN).status_code == 200


def test_only_officials(browser):
    event = Event(browser, score_entry="officials")
    b = event.scan()
    assert "Who are you?" not in b.get(event.table()).text
    assert b.submit(f"{event.table()}/claim", entry=event.entries()[0]).status_code == 403
    assert send(event.boss, event.table(), **WIN).status_code == 200


def test_switching_to_officials_only(event):
    from test_web import RULES
    b = event.scorer()
    event.boss.submit(f"{event.path}/settings", **RULES | {"score_entry": "officials"})
    assert send(b, event.table(), **WIN).status_code == 403
    assert "Only referees and organizers enter scores" in b.get(event.table()).text


def test_a_closed_round(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert "is closed" in send(b, event.table(), 2, **WIN).json()["error"]
    assert send(event.boss, event.table(), 2, **WIN).status_code == 200
    event.boss.submit(f"{event.path}/round/1/reopen")
    assert send(b, event.table(), 3, **WIN).status_code == 200


def test_requests_from_other_sites(event):
    b = event.scorer()
    assert b.post(f"{event.table()}/hands", json={"id": "phone-hand-1", **WIN}).status_code == 403
    for body in ("", "[]", "x", '{"id": 5}', "{}"):
        assert b.post(f"{event.table()}/hands", content=body, headers=JS).status_code == 400
    assert hands() == []


# ---- hands

def test_hands(event):
    b = event.scorer()
    send(b, event.table(), 1, **WIN)
    assert send(b, event.table(), 2, winner=None).json() == {"value": 0, "changes": [0, 0, 0, 0]}
    assert send(b, event.table(), 3, winner=2, discarder=None, patterns={"mixed-one-suit": 1, "value-honor": 2}).json()["value"] == 60
    assert points() == [150, -220, 155, -85] and points(2) == [None] * 4
    page = event.browser().get(event.table()).text
    assert "Mixed One-Suit" in page and "Nobody won" in page and "+150" in page and "−220" in page


def test_sending_twice(event):
    b = event.scorer()
    assert send(b, event.table(), 1, **WIN).json() == send(b, event.table(), 1, **WIN).json()
    assert len(hands()) == 1


@pytest.mark.parametrize("result", [
    {"winner": 4}, {"winner": "0"}, {"winner": True, "points": 5}, {"winner": 0}, {"winner": 0, "points": 72}, {"winner": 0, "points": "70"},
    {"winner": 0, "discarder": 0, "points": 70}, {"winner": 0, "points": 70, "patterns": {}}, {"winner": 0, "patterns": ["one-kong"]},
    {"winner": 0, "patterns": {"one-kong": 1.5}}, {"winner": 0, "patterns": {"no-such": 1}}, {"winner": 0, "patterns": {"one-kong": 1, "two-kong": 1}},
    {"winner": 0, "discarder": 1, "responsible": 0, "points": 70}, {"winner": 0, "discarder": 1, "responsible": None, "points": 70},
    {"winner": 1, "patterns": {"blessing-of-heaven": 1}},            # the first hand's East is seat 0
])
def test_results_that_cannot_be(event, result):
    b = event.scorer()
    assert send(b, event.table(), **result).status_code == 400
    assert hands() == []


def test_east_moves_on(event):
    b = event.scorer()
    send(b, event.table(), 1, winner=None)
    assert send(b, event.table(), 2, winner=1, discarder=None, patterns={"blessing-of-heaven": 1}).status_code == 200


def test_no_more_hands_than_planned(browser):
    event = Event(browser, hands="2")
    b = event.scorer()
    for n in (1, 2):
        send(b, event.table(), n, winner=None)
    assert send(b, event.table(), 3, winner=None).status_code == 400
    assert "Finished" in event.browser().get(f"{event.path}/round/1").text


def test_finishing_early(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    b.submit(f"{event.table()}/done", done="1")
    assert send(b, event.table(), 2, **WIN).status_code == 400
    b.submit(f"{event.table()}/done")
    assert send(b, event.table(), 2, **WIN).status_code == 200


# ---- corrections

def test_correcting(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    hand = hands()[0][0]
    at = f"{event.table()}/hands/{hand}"
    assert b.post(at, json={"revision": 1, "winner": 1, "points": 20}, headers=JS).json()["changes"] == [-20, 60, -20, -20]
    assert points() == [-20, 60, -20, -20]
    assert b.post(at, json={"revision": 1, **WIN}, headers=JS).status_code == 409                      # an old page
    event.boss.post(at, json={"revision": 2, **WIN}, headers=JS)
    page = event.browser().get(event.table()).text
    assert "Corrected by @budi" in page and "Before:" in page and points() == [210, -160, -25, -25]
    event.boss.post(at, json={"revision": 3, **WIN}, headers=JS)
    assert hands()[0][1] == 3                                        # nothing changed
    assert event.scan().post(at, json={"revision": 3, **WIN}, headers=JS).status_code == 403
    assert event.boss.post(f"{event.table(2)}/hands/{hand}", json={"revision": 3, **WIN}, headers=JS).status_code == 409


def test_removing(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    hand = hands()[0][0]
    assert b.post(f"{event.table()}/hands/{hand}/remove", json={"revision": 1}, headers=JS).status_code == 200
    assert points() == [None] * 4 and "Removed by Player" in event.browser().get(event.table()).text
    assert b.post(f"{event.table()}/hands/{hand}/remove", json={"revision": 2}, headers=JS).status_code == 409
    send(b, event.table(), 1, **WIN)                                 # a phone that sends the removed hand again
    assert len(hands()) == 1


def test_pointing_out_mistakes(event):
    b, other, stranger = event.scorer(), event.scan(), event.browser()
    send(b, event.table(), **WIN)
    hand = hands()[0][0]
    assert stranger.submit(f"{event.table()}/flag", hand=hand).status_code == 403
    assert other.submit(f"{event.table()}/flag").status_code == 400
    other.submit(f"{event.table()}/flag", hand=hand, note="It was <80>")
    assert "It was &lt;80&gt;" in event.boss.get(event.table()).text and "⚑ 1" in event.boss.get(f"{event.path}/round/1").text
    assert "⚑" not in stranger.get(f"{event.path}/round/1").text
    fid = re.search(r"/resolve/(\d+)", event.boss.get(event.table()).text)[1]
    assert other.submit(f"{event.table()}/resolve/{fid}").status_code == 403
    event.boss.submit(f"{event.table()}/resolve/{fid}")
    assert "It was &lt;80" not in event.boss.get(event.table()).text
    for _ in range(play.MOST_FLAGS):
        assert other.submit(f"{event.table()}/flag", note="x").status_code == 303
    assert other.submit(f"{event.table()}/flag", note="x").status_code == 400


# ---- codes

def test_codes_are_the_same_each_round(event):
    before = dict(event.codes)
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    b = event.browser()
    assert "opens the table by itself" in b.get(f"/t/{before[2]}").text
    event.start(2)
    assert b.get(f"/t/{before[2]}").headers["location"] == event.table(2, 2)
    page = event.boss.get(f"{event.path}/codes").text
    assert all(f"http://testserver/t/{code}" in page for code in before.values()) and page.split("<main")[1].count('class="segno"') == 2
    assert b.get("/t/nosuchcode").status_code == 404
    assert b.get(f"{event.path}/codes").status_code == 303


def test_codes_are_only_for_officials(event):
    page = event.browser().get(event.table()).text + event.browser().get(event.path).text + event.scan().get(event.table()).text
    assert not any(code in page for code in event.codes.values()) and 'class="segno"' not in page
    assert 'class="segno"' in event.boss.get(event.table()).text


# ---- the leaderboard

def test_leaderboard(event):
    b = event.scorer()
    send(b, event.table(), winner=0, discarder=1, points=70)
    page = event.browser().get(event.path).text
    assert "+14.49" in page and "−12.65" in page and "+210" in page and "Live" in page
    with SessionLocal() as db:
        first = db.scalar(select(Seat).where(Seat.table == 1, Seat.seat == 0)).entry.name
    assert re.search(r'class="rank">(\d+)</td>\s*<th scope="row">([^<\n]+)', page)[2].strip() == first


def test_updating_by_itself(event):
    guest = event.browser()

    def stamp():
        return re.search(r'data-stamp="([^"]+)"', guest.get(event.path).text)[1]
    old = stamp()
    pages = (event.path, f"{event.path}/round/1", event.table())
    for page in pages:
        assert guest.get(page, headers={"x-live": old}).status_code == 304
    b = event.scorer()
    send(b, event.table(), **WIN)
    assert stamp() != old
    for page in pages:
        r = guest.get(page, headers={"x-live": old})
        assert r.status_code == 200 and "set-cookie" not in r.headers
    last = stamp()                                                   # everything that shows changes it
    event.boss.submit(f"{event.path}/penalties", round=1, entry=event.entries()[0], points=10, off="raw", reason="Late")
    assert stamp() != last


def test_penalties(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    entry = event.entries()[0]
    form = {"round": 1, "entry": entry, "points": "14", "off": "raw", "reason": "Late"}
    assert b.submit(f"{event.path}/penalties", **form).status_code == 303 and "Late" not in b.get(f"{event.path}/penalties").text
    event.boss.submit(f"{event.path}/penalties", **form)
    guest = event.browser()
    assert "+196" in guest.get(event.path).text and "+14.00" in guest.get(event.path).text
    page = guest.get(f"{event.path}/penalties").text
    assert "Late" in page and "@budi" in page and "/remove" not in page
    pid = re.search(r"/penalties/(\d+)/remove", event.boss.get(f"{event.path}/penalties").text)[1]
    event.boss.submit(f"{event.path}/penalties/{pid}/remove")
    assert "+210" in guest.get(event.path).text and "Removed by @budi" in guest.get(f"{event.path}/penalties").text
    for wrong in ({"points": "0"}, {"points": "x"}, {"reason": " "}, {"round": 2}, {"entry": 999}, {"off": "luck"}):
        assert event.boss.submit(f"{event.path}/penalties", **form | wrong).status_code == 400


def test_finishing_a_tournament(event):
    b = event.scorer()
    send(b, event.table(), **WIN)
    assert event.boss.submit(f"{event.path}/finish", done="1").status_code == 400                      # a round is open
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert b.submit(f"{event.path}/finish", done="1").status_code == 303
    event.boss.submit(f"{event.path}/finish", done="1")
    guest = event.browser()
    page = guest.get(event.path).text
    assert "Final results" in page and "+210" in page
    assert guest.get("/").text.index("Past tournaments") < guest.get("/").text.index("Piala Jakarta")
    assert "is finished" in guest.get(f"/t/{event.codes[1]}").text
    assert send(event.boss, event.table(), 2, **WIN).status_code == 403
    assert event.boss.submit(f"{event.path}/round/2/draw", seating="random").status_code == 403
    assert event.boss.submit(f"{event.path}/round/1/reopen").status_code == 403
    event.boss.submit(f"{event.path}/finish")
    assert send(event.boss, event.table(), 2, **WIN).status_code == 200


def test_substitutes_are_not_ranked(browser):
    event = Event(browser, players=4)
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        t.entries[3].kind = "substitute"
        db.commit()
    page = event.browser().get(event.path).text
    assert page.split('id="board"')[1].count('class="rank"') == 3


def test_many_phones_at_once(event):
    """Every hand counts once, whoever is quicker."""
    from concurrent.futures import ThreadPoolExecutor
    b = event.scorer()
    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(lambda n: send(b, event.table(), n % 6, winner=0, discarder=None, points=5).status_code, range(12)))
    assert found == [200] * 12 and len(hands()) == 6 and points() == [90, -30, -30, -30]
    with SessionLocal() as db:
        assert db.scalar(select(GameTable).where(GameTable.number == 1)).version >= 7


def test_tables_in_indonesian(event):
    b = event.scorer()
    send(b, event.table(), 1, winner=0, discarder=1, responsible=2, patterns={"mixed-one-suit": 1})
    send(b, event.table(), 2, winner=None)
    event.scan().submit(f"{event.table()}/flag", note="80")
    for who in (b, event.boss, event.scan()):
        who.submit("/language", code="id", back="/")
        for address in (event.path, event.table(), f"{event.path}/round/1", f"{event.path}/penalties", f"/t/{event.codes[1]}"):
            page = re.sub(r"Player \d", "", who.get(address).text)
            assert not re.search(r"\b(the|Round|Players|Save|Table|Hand|hands|won|nobody)\b", re.sub(r"<script.*?</script>|<[^>]*>", " ", page, flags=re.S)), address


# ---- tiles

TILES = {"hand": [*"1m 2m 3m 5m 6m 7m 9m 9m".split(), "1z", "1z", "1z"], "melds": [{"kind": "triplet", "tile": "2z", "open": True}], "win": "3m"}


def test_tiles_are_scored_here(event):
    b = event.scorer()
    lost = send(b, event.table(), 1, winner=0, discarder=1, tiles=TILES, patterns={"four-kong": 1})
    assert lost.status_code == 400                                   # one or the other
    assert send(b, event.table(), 2, winner=0, discarder=1, tiles=TILES).json()["value"] == 50           # East's own wind
    assert send(b, event.table(), 3, winner=2, discarder=1, tiles=TILES).json()["value"] == 50           # South, in the second hand
    assert send(b, event.table(), 4, winner=0, discarder=1, tiles=TILES, lucky=["final-discard"]).json()["value"] == 50
    for lucky in (["final-draw"], ["win-on-kong"], ["seven-pairs"], "final-discard", [[]]):
        assert send(b, event.table(), 5, winner=0, discarder=1, tiles=TILES, lucky=lucky).status_code == 400
    page = event.browser().get(event.table()).text
    assert "Mixed One-Suit" in page and 'aria-label="East wind"' in page


def test_removing_a_hand_changes_later_winds(event):
    b = event.scorer()
    send(b, event.table(), 1, winner=None)
    assert send(b, event.table(), 2, winner=0, discarder=1, tiles=TILES).json()["value"] == 40           # North by then
    b.post(f"{event.table()}/hands/{hands()[0][0]}/remove", json={"revision": 1}, headers=JS)
    assert hands()[1][1:] == (2, 50, False) and points()[0] == 150


def test_correcting_tiles(event):
    b = event.scorer()
    send(b, event.table(), 1, winner=0, discarder=1, tiles=TILES)
    at = f"{event.table()}/hands/{hands()[0][0]}"
    b.post(at, json={"revision": 1, "winner": 0, "discarder": 1, "tiles": TILES}, headers=JS)
    assert hands()[0][1] == 1                                        # nothing changed
    b.post(at, json={"revision": 1, "winner": 1, "discarder": 0, "tiles": TILES}, headers=JS)
    assert hands()[0][1:3] == (2, 50)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
@pytest.mark.parametrize("ruleset, script, cases", [
    ("orama-108", "orama.js", {
        "winner": {}, "winner check": {"winner": "none"}, "winner how hand check": {"winner": "0", "mode": "points"},
        "winner how jokers hand check": {"winner": "0", "mode": "tiles", "use": True},                   # tiles show what the jokers were for, and flowers are picked with them
        "winner how jokers use flowers hand sets check": {"winner": "0", "mode": "patterns", "use": True, "sets": True},
        "winner how jokers flowers hand sets check": {"winner": "0", "mode": "patterns", "sets": True}}),
    ("zung-jung", "zung_jung.js", {
        "winner": {}, "winner check": {"winner": "none"}, "winner how hand check": {"winner": "0", "mode": "patterns"}}),
])
def test_the_form_is_asked_page_by_page(browser, ruleset, script, cases):
    path = Path(mahjongnet.__file__).parent / "static" / script
    run = "const R = require(process.argv[1]); console.log(JSON.stringify(JSON.parse(process.argv[2]).map(now => R.pages(now).join(' '))));"
    done = subprocess.run([shutil.which("node"), "-e", run, str(path), json.dumps(list(cases.values()))], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == list(cases)
    event = Event(browser, ruleset=ruleset)
    page = event.scorer().get(event.table()).text
    shown = set(" ".join(re.findall(r'data-page="([^"]+)"', page)).split())
    assert set(" ".join(cases).split()) <= shown and 'id="so-far"' in page and 'name="explain"' in page and 'id="next"' in page


def test_deleting_one_with_scores(event):
    """Organizers have to type its name. It's gone from the statistics too, and admins can see who did it."""
    b, path = event.boss, event.path
    assert send(event.scorer(), event.table(), 1, **WIN).status_code == 200
    with SessionLocal() as db:
        name = db.scalar(select(Tournament.name))
    assert name in b.get(f"{path}/delete").text and f'href="{path}/delete"' in b.get(f"{path}/settings").text and f"{path}/delete" not in b.get(path).text
    for wrong in ({}, {"sure": "1"}, {"name": name + "x"}):
        assert b.submit(f"{path}/delete", **wrong).status_code == 400
    assert b.get(path).status_code == 200
    assert b.submit(f"{path}/delete", name=f" {name.upper()} ").status_code == 303 and b.get(path).status_code == 404
    with SessionLocal() as db:
        assert not db.scalar(select(Hand)) and not db.scalar(select(Entry))
        assert (note := db.scalar(select(AdminNote))).what == "deleted-tournament" and name in note.about
