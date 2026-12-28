"""Casual play: one table without a tournament."""

import re

import pytest
from sqlalchemy import select

from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, CasualHand, CasualPlayer
from test_play import JS, WIN
from test_web import a_club

GUESTS = ["@budi", "@sari", "Pak Joko", "Dewi"]
DRAW = {"winner": None}


def seats(names):
    return {f"seat{n}": name for n, name in enumerate(names)}


def opened(b, names=GUESTS, **values):
    r = b.submit("/play/new", **seats(names), **values)
    assert r.status_code == 303, re.findall(r'role="alert">(.*?)<', r.text)
    return r.headers["location"]


def at_table():
    with SessionLocal() as db:
        return {p.seat: p.id for p in db.scalars(select(CasualPlayer)) if p.seat is not None}


def send(b, path, n=1, who=None, **result):
    ids = at_table()
    return b.post(f"{path}/hands", json={"id": f"phone-hand-{n}", "seats": who or [ids[s] for s in range(4)], **result}, headers=JS)


def totals():
    from mahjongnet.casual import totals
    with SessionLocal() as db:
        return {s.player.label: (s.rank, s.points, s.hands) for s in totals(db.scalar(select(CasualGame)))}


def last():
    with SessionLocal() as db:
        hand = db.scalars(select(CasualHand).order_by(CasualHand.id.desc())).first()
        return hand.id, hand.revision


@pytest.fixture
def people(browser):
    return browser("budi"), browser("sari"), browser()


def test_playing(people):
    budi, sari, visitor = people
    path = opened(budi)
    assert send(budi, path, **WIN).json() == {"value": 70, "changes": [210, -160, -25, -25]}
    assert send(budi, path, **WIN).status_code == 200                # sent twice, counted once
    assert totals() == {"budi": (1, 210, 1), "Pak Joko": (2, -25, 1), "Dewi": (2, -25, 1), "sari": (4, -160, 1)}
    page = budi.get(path)
    assert 'id="score"' in page.text and page.headers["x-robots-tag"] == "noindex" and "+210" in page.text
    for b in (sari, visitor):                                        # they can follow it
        page = b.get(path).text
        assert "+210" in page and 'id="score"' not in page and "Change players" not in page and "End the game" not in page
        assert send(b, path, 2, **WIN).status_code == 403
        b.submit(f"{path}/end", ended="1")
        b.submit(f"{path}/delete", sure="1")
        assert b.submit(f"{path}/seats", **seats(["A", "B", "C", "D"])).status_code in (303, 403)
    assert len(at_table()) == 4 and totals()["budi"] == (1, 210, 1)
    assert "Pak Joko" in sari.get("/play").text and "Pak Joko" in sari.get("/").text and visitor.get("/play").status_code == 303
    assert "Pak Joko" not in visitor.get("/").text and "Pak Joko" not in visitor.get("/u/budi").text


def test_changing_players(people):
    budi, *_ = people
    path = opened(budi)
    before = at_table()
    send(budi, path, 1, **WIN)
    assert budi.submit(f"{path}/seats", **seats(["@budi", "@sari", "pak joko", "Rina"])).status_code == 303
    assert at_table()[2] == before[2] and at_table()[3] != before[3]
    send(budi, path, 2, winner=3, discarder=0, points=70)
    assert totals() == {"Rina": (1, 210, 1), "budi": (2, 50, 2), "Dewi": (3, -25, 1), "Pak Joko": (4, -50, 2), "sari": (5, -185, 2)}
    page = budi.get(path).text
    assert "Everyone so far" in page and "Not at the table now" in page and "Rina won on a tile from budi" in page
    # Dewi comes back, in another seat, and still has her points. A hand from before that arrives late is still hers.
    budi.submit(f"{path}/seats", **seats(["Dewi", "@sari", "Pak Joko", "Rina"]))
    assert at_table()[0] == before[3]
    send(budi, path, 3, who=[before[n] for n in range(4)], **DRAW)
    assert totals()["Dewi"] == (3, -25, 2) and totals()["Rina"] == (1, 210, 1)
    # Correcting a hand doesn't change who played it.
    hand, revision = 1, 1
    r = budi.post(f"{path}/hands/{hand}", json={"revision": revision, "winner": 3, "discarder": 0, "points": 70}, headers=JS)
    assert r.json()["changes"][3] == 210 and totals()["Dewi"][1] == 210 and totals()["Rina"][1] == 210
    assert budi.post(f"{path}/hands/{hand}", json={"revision": 1, **DRAW}, headers=JS).status_code == 409
    assert "Corrected" in budi.get(path).text and "Before: budi won on a tile from sari" in budi.get(path).text


def test_players_who_never_played(people):
    """A wrong name leaves no trace if it's put right before the first hand."""
    budi, *_ = people
    path = opened(budi, ["@budi", "@sari", "Pak Joko", "Dwei"])
    budi.submit(f"{path}/seats", **seats(GUESTS))
    assert set(totals()) == {"budi", "sari", "Pak Joko", "Dewi"} and "Dwei" not in budi.get(path).text


def test_seats_that_cannot_be(people):
    budi, *_ = people
    for names, why in ((["@budi", "@nobody", "C", "D"], "no account called @nobody"), (["@budi", "", "C", "D"], "each of the four"),
                       (["@budi", "@Budi", "C", "D"], "only have one seat"), (["@budi", "dewi", "Dewi", "D"], "only have one seat")):
        r = budi.submit("/play/new", **seats(names))
        assert r.status_code == 400 and why in r.text and 'value="D"' in r.text
    path = opened(budi)
    assert budi.submit(f"{path}/seats", **seats(["A", "A", "B", "C"])).status_code == 400
    ids = at_table()
    for who in ([ids[0]] * 4, [ids[0], ids[1], ids[2], 99], [ids[0], ids[1], ids[2]], "x", [ids[0], ids[1], ids[2], True], [ids[0], ids[1], ids[2], [1]]):
        assert send(budi, path, who=who, **WIN).status_code == 409
    assert totals()["budi"] == (1, 0, 0)


def test_names(people):
    budi, sari, _ = people
    path = opened(budi, ["@budi", "Sari", "Pak Joko", "Dewi"])
    send(budi, path, **WIN)
    ids = at_table()
    assert "Pak Joko" not in sari.get("/play").text
    assert budi.submit(f"{path}/name", player=ids[1], name="dewi").status_code == 400
    budi.submit(f"{path}/name", player=ids[1], name="@sari")
    assert totals()["sari"][1] == -160 and "Pak Joko" in sari.get("/play").text
    sari.submit(f"{path}/leave")                                     # she doesn't want her account in it
    assert totals()["sari"][1] == -160 and "Pak Joko" not in sari.get("/play").text and "/u/sari" not in budi.get(path).text


def test_the_end(people):
    budi, *_ = people
    path = opened(budi)
    send(budi, path, **WIN)
    budi.submit(f"{path}/end", ended="1")
    page = budi.get(path).text
    assert "Final scores" in page and 'id="score"' not in page
    assert send(budi, path, 2, **WIN).status_code == 403 and budi.submit(f"{path}/seats", **seats(GUESTS)).status_code == 403
    assert path not in budi.get("/").text and path in budi.get("/play").text
    budi.submit(f"{path}/end")
    assert send(budi, path, 2, **WIN).status_code == 200
    assert budi.submit(f"{path}/delete").status_code == 400
    assert budi.submit(f"{path}/delete", sure="1").headers["location"] == "/play" and budi.get(path).status_code == 404


def test_removing_with_orama(people):
    """The table's wind changes after four hands, so the hand after a removed one is worth something else."""
    budi, *_ = people
    path = opened(budi, ruleset="orama-108", minimum="5")
    tiles = {"hand": "1z 1z 1z 2m 3m 4m 6m 7m 8m 9m 9m 5m 6m 7m".split(), "melds": [], "jokers": 0, "flowers": []}
    for n in range(4):
        assert send(budi, path, n, **DRAW).status_code == 200
    first = send(budi, path, 5, winner=0, discarder=1, tiles=tiles).json()["value"]
    hand, revision = last()
    budi.post(f"{path}/hands/{hand - 4}/remove", json={"revision": 1}, headers=JS)
    with SessionLocal() as db:
        kept = db.get(CasualHand, hand)
        # As the fifth hand its winner was east in a south round. As the fourth they're south in an east round.
        assert kept.revision == revision + 1 and kept.value == first
        assert "seat-wind" not in kept.result["patterns"] and "table-wind" in kept.result["patterns"]
        assert "seat-wind" in kept.history[0]["result"]["patterns"] and "table-wind" not in kept.history[0]["result"]["patterns"]
    page = budi.get(path).text
    assert "Removed hands" in page and "orama_tiles.js" in page and "zung_jung.js" not in page


def test_in_indonesian_and_updating(people):
    budi, _, visitor = people
    path = opened(budi)
    budi.submit("/language", code="id")
    page = budi.get(path).text
    assert "Ganti pemain" in page and "Akhiri permainan" in page and "Main santai" in budi.get("/play/new").text
    stamp = re.search(r'data-stamp="([^"]+)"', visitor.get(path).text)[1]
    assert visitor.get(path, headers={"x-live": stamp}).status_code == 304
    send(budi, path, **WIN)
    assert visitor.get(path, headers={"x-live": stamp}).status_code == 200


def test_requests_from_other_sites(people):
    budi, *_ = people
    path = opened(budi)
    assert budi.post(f"{path}/hands", json={"id": "phone-hand-1", **WIN}).status_code == 403
    assert budi.post(f"{path}/end", data={"ended": "1"}).status_code == 403


def test_the_way_there_from_a_club(people):
    budi, sari, visitor = people
    a_club(budi)
    organizer, member, other = (b.get("/c/jakarta").text for b in people)
    assert 'href="/play/new"' in organizer and "New tournament" in organizer
    assert 'href="/play/new"' in member and "New tournament" not in member and 'href="/play/new"' not in other
