"""Casual play: one table without a tournament."""

import re

import pytest
from sqlalchemy import select

from mahjongnet import casual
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
    assert 'href="/log"' in sari.get("/play").text and 'class="back"><a href="/play"' in sari.get("/log").text and 'class="back"><a href="/"' in visitor.get("/log").text
    assert "Pak Joko" in visitor.get("/").text and "Pak Joko" not in visitor.get("/u/budi").text


def test_changing_players(people):
    budi, sari, _ = people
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
    assert 'aria-label="Edit hand 1"' in budi.get(path).text and "Edit hand" not in sari.get(path).text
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
    assert "Ganti pemain" in page and "Akhiri sesi" in page and "Main santai" in budi.get("/play/new").text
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
    assert 'href="/play/new?club=jakarta"' in organizer and "New tournament" in organizer
    assert 'href="/play/new?club=jakarta"' in member and "New tournament" not in member and "/play/new" not in other


def test_a_table_that_its_opener_forgot(browser):
    """Admins can end it, and whoever runs its club."""
    admin, boss, referee, member, opener, stranger = (browser(n) for n in ("admin1", "budi", "wasit", "ani", "sari", "tono"))
    a_club(boss)
    boss.submit("/c/jakarta/people", username="wasit", role="referee")
    path = opened(opener, ["@sari", "Budi", "Pak Joko", "Dewi"])
    send(opener, path, **WIN)
    end = f'action="{path}/end"'

    def may(b):
        return end in b.get(path).text, b.submit(f"{path}/end", ended="1").status_code
    assert may(boss) == may(referee) == (False, 403) and "Casual tables still open" not in boss.get("/c/jakarta").text       # sari isn't in the club
    for name in ("sari", "ani"):
        boss.submit("/c/jakarta/people", username=name, role="member")
    assert may(boss) == (False, 403)                                 # the game still isn't the club's
    opener.submit(f"{path}/club", club="jakarta")
    assert may(member) == may(stranger) == (False, 403) and browser().submit(f"{path}/end", ended="1").status_code != 200
    assert path in referee.get("/c/jakarta").text and path not in member.get("/c/jakarta").text and path not in browser().get("/c/jakarta").text
    assert may(admin) == (False, 403)                                # not before they confirm: see test_admin.py
    for b in (boss, referee):
        assert may(b) == (True, 303)
        page = b.get(path).text
        assert "Final scores" in page and "sari can still play on" in page and end not in page and path not in b.get("/c/jakarta").text
        assert b.submit(f"{path}/end").status_code == 403            # only sari can go on
        assert opener.submit(f"{path}/end").status_code == 303 and end in opener.get(path).text
    assert send(boss, path, 2, **WIN).status_code == 403 and boss.submit(f"{path}/delete", sure="1").status_code == 403
    assert totals()["sari"][1] == 210


def test_handing_it_over(browser):
    """Whoever runs it can, and an organizer of its club. An admin needs their powers: see test_admin.py."""
    boss, referee, opener, next_one, stranger = (browser(n) for n in ("budi", "wasit", "sari", "ani", "tono"))
    a_club(boss)
    boss.submit("/c/jakarta/people", username="wasit", role="referee")
    boss.submit("/c/jakarta/people", username="sari", role="member")
    path = opened(opener, ["@sari", "Budi", "Pak Joko", "Dewi"], club="-")
    form = f'action="{path}/hand-over"'

    def give(b, name):
        return b.submit(f"{path}/hand-over", username=name).status_code
    send(opener, path, **WIN)
    hand, revision = last()
    assert opener.post(f"{path}/hands/{hand}", json={"revision": revision, **DRAW}, headers=JS).status_code == 200
    opener.submit(f"{path}/seats", **seats(["@sari", "Budi", "Pak Joko", "Wei"]))
    assert form not in boss.get(path).text and give(boss, "ani") == 403                                    # the game isn't the club's yet
    opener.submit(f"{path}/club", club="jakarta")
    for b in (referee, stranger):
        assert form not in b.get(path).text and give(b, "tono") == 403
    assert form in opener.get(path).text and give(opener, "nobody") == give(opener, "") == give(opener, "@sari") == 400
    assert give(opener, "@ani") == 303
    page = opener.get(path).text
    assert "Table run by ani" in page and "Table opened by" not in page and "The table was handed over: sari → ani" in page and form not in page
    assert "Corrected by @sari" in page and "@ani" not in page.split("Change log")[1]                      # what sari did stays sari's
    assert send(opener, path, 2, **WIN).status_code == 403 and send(next_one, path, 2, **WIN).status_code == 200
    assert path in next_one.get("/play").text
    assert form in boss.get(path).text and give(boss, "@budi") == 303                                      # to themselves
    assert send(boss, path, 3, **WIN).status_code == 200 and send(next_one, path, 4, **WIN).status_code == 403
    boss.submit(f"{path}/end", ended="1")
    assert give(boss, "sari") == 303 and opener.submit(f"{path}/end").status_code == 303


def club_of_last():
    with SessionLocal() as db:
        club = db.scalar(select(CasualGame).order_by(CasualGame.id.desc())).club
        return club and club.name


def test_choosing_a_club(people):
    budi, sari, _ = people
    assert "Which club is it for?" not in budi.get("/play/new").text
    path = opened(budi)
    assert club_of_last() is None and f'action="{path}/club"' not in budi.get(path).text

    def chosen(b, address="/play/new"):
        return re.findall(r'name="club" value="([^"]*)" required checked', b.get(address).text)
    a_club(budi)
    assert chosen(budi) == ["jakarta"]                               # their only one
    opened(budi, club="-")
    assert club_of_last() is None
    opened(budi)
    assert club_of_last() == "jakarta"
    budi.submit("/new-club", title="Klub Bogor", name="bogor")
    sari.submit("/new-club", title="Klub Solo", name="solo")
    opened(budi, club="-")
    assert club_of_last() is None and chosen(budi) == ["-"]           # as last time
    assert chosen(budi, "/play/new?club=bogor") == ["bogor"] and chosen(budi, "/play/new?club=solo") == ["+"] and chosen(budi, "/play/new?club=nope") == ["-"]
    path = opened(budi, club="bogor")
    assert club_of_last() == "bogor" and chosen(budi) == ["bogor"] and "Klub Bogor" in sari.get(path).text
    assert path in budi.get("/c/bogor").text and path not in budi.get("/c/jakarta").text
    assert budi.submit("/play/new", **seats(GUESTS), club="nope").status_code == budi.submit(f"{path}/club", club="nope").status_code == 400
    assert sari.submit(f"{path}/club", club="solo").status_code == 403
    assert budi.submit(f"{path}/club", club="jakarta").status_code == 303 and club_of_last() == "jakarta"
    budi.submit(f"{path}/club", club="-")
    assert club_of_last() is None
    budi.submit(f"{path}/club", club="jakarta")
    budi.submit("/c/jakarta/delete", sure="1")
    assert club_of_last() is None and budi.get(path).status_code == 200


def test_a_club_that_they_are_not_in(browser):
    boss, referee, opener, stranger = (browser(n) for n in ("budi", "wasit", "sari", "tono"))
    a_club(boss)
    boss.submit("/c/jakarta/people", username="wasit", role="referee")
    page = opener.get("/play/new").text
    assert "A club on this server" in page and '<option value="jakarta">' in page and 'value="-" required checked' in page
    assert '<option value="jakarta" selected>' in opener.get("/play/new?club=jakarta").text                # from the club's page
    r = opener.submit("/play/new", **seats(GUESTS), club="+")
    assert r.status_code == 400 and "Choose one of the clubs" in r.text and 'value="+" required checked' in r.text
    assert '<option value="jakarta" selected>' in opener.submit("/play/new", seat0="@sari", club="+", other="jakarta").text               # another mistake keeps it
    path = opened(opener, club="+", other="jakarta")
    assert club_of_last() == "jakarta" and path in boss.get("/c/jakarta").text
    assert opener.submit(f"{path}/club", club="+").status_code == 400 and club_of_last() == "jakarta"     # nothing was chosen
    send(opener, path, **WIN)
    opener.submit(f"{path}/end", ended="1")
    assert "Pak Joko" in browser().get("/c/jakarta/leaderboard").text

    form = f'action="{path}/club/take-out"'
    for b in (referee, stranger, opener):
        assert form not in b.get(path).text and b.submit(f"{path}/club/take-out", club="jakarta").status_code == 403
    assert form in boss.get(path).text and boss.submit(f"{path}/club/take-out", club="bogor").status_code == 409
    assert boss.submit(f"{path}/club/take-out", club="jakarta").status_code == 303 and club_of_last() is None
    page = boss.get(path).text
    assert form not in page and "The club was changed: Klub Jakarta → No club" in page and "@budi" in page.split("Change log")[1]
    assert "Pak Joko" not in browser().get("/c/jakarta/leaderboard").text and boss.submit(f"{path}/club/take-out", club="jakarta").status_code == 409


def test_a_new_table_starts_like_the_last(people):
    budi, sari, _ = people
    first = budi.get("/play/new").text
    assert "The same four" not in first and 'value="zung-jung" checked' in first and "the Chinese official rules" in first and "data-stepped" in first and first.index("Draw lots") < first.index("Rules of play") < first.index("Uma")
    opened(budi, ruleset="riichi", uma="20-10", length="east")
    page = budi.get("/play/new").text
    for name, value in (("ruleset", "riichi"), ("uma", "20-10"), ("length", "east"), ("draw", "no")):
        assert f'name="{name}" value="{value}" checked' in page, name
    assert "the Chinese official rules" not in page and "data-stepped" not in budi.submit("/play/new", seat0="@budi").text                    # a mistake: all on one page
    assert "The same four as last time: budi, sari, Pak Joko, Dewi" in page and 'value="Pak Joko" list' not in page
    again = budi.get("/play/new?again=1").text
    assert re.findall(r'name="seat\d" value="([^"]*)"', again) == GUESTS and "The same four" not in again
    assert "The same four" not in sari.get("/play/new").text and sari.get("/play/new?again=1").status_code == 200


def test_somebody_in_several_clubs_has_to_say(people):
    budi, *_ = people
    a_club(budi)
    budi.submit("/new-club", title="Klub Bogor", name="bogor")
    assert 'value="bogor" required>' in budi.get("/play/new").text and "required checked" not in budi.get("/play/new").text
    r = budi.submit("/play/new", **seats(GUESTS))
    assert r.status_code == 400 and "Choose which club" in r.text and "Pak Joko" in r.text


def test_changes_are_in_the_history(people):
    from mahjongnet import casual
    budi, _, visitor = people
    path = opened(budi)

    def log():
        with SessionLocal() as db:
            return {n: (s.replaced, s.moved, s.at is not None) for n, s in casual.swaps(db.scalar(select(CasualGame))).items()}
    budi.submit(f"{path}/seats", **seats(["@budi", "@sari", "Pak Joko", "Rina"]))
    assert log() == {}                                               # nobody has played yet
    send(budi, path, 1, **WIN)
    budi.submit(f"{path}/seats", **seats(["@budi", "@sari", "Pak Joko", "Wrong"]))
    budi.submit(f"{path}/seats", **seats(["@budi", "@sari", "Pak Joko", "Dewi"]))
    assert log() == {1: ([("Dewi", "Rina")], [], True)}              # only what it came to
    send(budi, path, 2, **WIN)
    send(budi, path, 3, **WIN)
    budi.submit(f"{path}/seats", **seats(["@sari", "@budi", "Pak Joko", "Dewi"]))
    budi.submit(f"{path}/seats", **seats(["@budi", "@sari", "Pak Joko", "Dewi"]))
    assert list(log()) == [1]                                        # taken back
    budi.submit(f"{path}/seats", **seats(["@sari", "@budi", "Rina", "Pak Joko"]))
    assert log()[3] == ([("Rina", "Dewi")], ["sari", "budi", "Pak Joko"], True)
    page = re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", visitor.get(path).text))
    assert "After hand 1 Dewi replaced Rina" in page and "After hand 3 Rina replaced Dewi Changed seats: sari, budi, Pak Joko" in page
    assert page.index("After hand 3") < page.index("Hand 3 ·") < page.index("After hand 1") < page.index("Hand 1 ·")
    with SessionLocal() as db:
        rina = db.scalar(select(CasualPlayer.id).where(CasualPlayer.name == "Rina"))
    budi.submit(f"{path}/name", player=rina, name="Rina S.")
    assert log()[1][0] == [("Dewi", "Rina S.")]                      # the same person
    assert budi.post(f"{path}/hands/1/remove", json={"revision": 1}, headers=JS).status_code == 200
    assert list(log()) == [2]                                        # what's left was played by the same four
    with SessionLocal() as db:                                       # as in games from before times were kept
        db.scalar(select(CasualGame)).swaps = []
        db.commit()
    assert log()[2][2] is False and "replaced" in visitor.get(path).text


def test_the_length_of_a_riichi_game(browser):
    b = browser("budi")
    browser("sari")
    path = opened(b, ruleset="riichi", length="east")
    assert "East game" in b.get(path).text and '"most": 4' in b.get(path).text
    win = {"winner": 1, "discarder": 2, "han": 1, "fu": 30, "riichi": []}
    assert send(b, path, 1, **win | {"winner": 0}).status_code == 200  # East won, so this one is repeated
    for n in range(2, 6):
        assert send(b, path, n, **win | {"winner": (n - 1) % 4, "discarder": n % 4}).status_code == 200, n
    page = b.get(path).text
    assert "All the hands of this game have been played." in page and "then end the game." in page and "East round" not in page
    assert send(b, path, 6, **win).status_code == 400
    south = opened(b, ruleset="riichi", length="south")
    assert "<strong>East round</strong> <span>Hand 1 of 4<" in b.get(south).text
    for n in range(1, 5):
        send(b, south, n, **win | {"winner": n % 4, "discarder": (n + 1) % 4})
    assert "<strong>South round</strong> <span>Hand 1 of 4<" in b.get(south).text and "#t2z" in b.get(south).text
    assert '"most": 200' in b.get(opened(b, ruleset="riichi")).text and '"most": 200' in b.get(opened(b, ruleset="orama-108", length="east")).text


def ends(b, endings, hands, length="east"):
    """Why the game is over after these hands, each (winner, discarder, han) or who was tenpai in a draw. Seats: Budi, Sari, Joko, Dewi."""
    path = opened(b, ruleset="riichi", length=length, ending=endings)
    for n, hand in enumerate(hands):
        result = {"winner": None, "tenpai": hand, "riichi": []} if isinstance(hand, list) else {"winner": hand[0], "discarder": hand[1], "han": hand[2], "fu": 30, "riichi": []}
        r = send(b, path, n, seats_of(path), **result)
        assert r.status_code == 200, r.text
    with SessionLocal() as db:
        found = casual.finish(casual.find(db, path.rsplit("/")[-1]))
        return path, found and (found.why, found.player and found.player.label, found.points)


def seats_of(path):
    with SessionLocal() as db:
        return [p.id for p in casual.find(db, path.rsplit("/")[-1]).seated]


SMALL = [(1, 2, 1), (2, 3, 1), (3, 0, 1)]                            # three times 1000, so nobody is far ahead before the last hand


def test_sudden_death(browser):
    b = browser("budi")
    browser("sari")
    path, found = ends(b, ["sudden"], [*SMALL, (0, 3, 1)])
    page = b.get(path).text
    assert found is None and "Sudden death: the game is over as soon as somebody has 30,000 points" in page and "<strong>South round</strong>" in page and '"most": 8' in page and 'data-over=""' in page
    path, found = ends(b, ["sudden"], [*SMALL, (0, 3, 1), (1, 2, 4)])
    page = b.get(path).text
    assert found == ("target", "sari", 34_000) and "The game is over: sari has 34,000 points." in page and 'data-over="1"' in page and 'name="ended"' in page
    assert ends(b, ["sudden"], [(1, 2, 4), (2, 3, 1), (3, 0, 1), (0, 3, 1)])[1] == ("target", "sari", 33_000)             # somebody had enough in time
    path, found = ends(b, ["sudden"], [*SMALL, (0, 3, 1)] * 2)
    assert found == ("played", None, 0) and send(b, path, 9, seats_of(path), winner=None, riichi=[], tenpai=[]).status_code == 400
    assert ends(b, [], [*SMALL, (0, 3, 1)])[1] == ("played", None, 0)


def test_the_dealer_may_stop(browser):
    b, sari = browser("budi"), browser("sari")
    path, found = ends(b, ["stop"], [*SMALL, (3, 0, 4)])
    assert found[:2] == ("stop", "Dewi")
    page = b.get(path).text
    assert "Dewi won the last hand as East" in page and "To play on" in page and 'data-over=""' in page and "<strong>East round</strong>" in page
    assert "To play on" not in sari.get(path).text and "Dewi won the last hand as East" in sari.get(path).text
    assert send(b, path, 9, seats_of(path), winner=0, discarder=1, han=1, fu=30, riichi=[]).status_code == 200                       # they played on
    assert "All the hands" in b.get(path).text
    assert ends(b, [], [*SMALL, (3, 0, 4)])[1] is None
    assert ends(b, ["stop"], [*SMALL[:2], (3, 0, 4)])[1] is None     # they weren't East
    assert ends(b, ["stop"], [(1, 2, 4), *SMALL[1:], (3, 0, 1)])[1] is None                                                          # not first
    assert ends(b, ["stop"], [*SMALL, (3, 0, 4), [3]])[1] is None    # tenpai isn't enough
    assert ends(b, ["stop", "sudden"], [*SMALL, (3, 0, 2)])[1] is None                                                               # first, but without 30,000
    assert ends(b, ["stop", "sudden"], [*SMALL, (3, 0, 4)])[1][0] == "stop"


def test_below_zero(browser):
    b = browser("budi")
    browser("sari")
    path, found = ends(b, ["below"], [(1, 2, 13)])
    assert found == ("below", "Pak Joko", -7000) and "The game is over: Pak Joko has less than 0 points." in b.get(path).text
    assert ends(b, ["below"], [(1, 2, 8), (2, 3, 1)], "south")[1] is None and ends(b, [], [(1, 2, 13)])[1] is None
    assert b.submit(f"{path}/end", ended="1").status_code == 303 and "The game is over" not in b.get(path).text
    page = b.get("/play/new").text                                   # the next one has the last one's rules, and without a length there are none
    assert 'value="below" checked' not in page
    ends(b, ["below", "stop", "nonsense"], [])
    page = b.get("/play/new").text
    assert 'value="below" checked' in page and 'value="stop" checked' in page and 'value="sudden" checked' not in page
    assert ends(b, ["below"], [(1, 2, 13)], "free")[1] is None and 'value="below" checked' not in b.get("/play/new").text


def test_going_on_from_the_front_page(people):
    """A game that somebody is in the middle of is on top, and not among the others again. Its scores are in the buttons for who won."""
    budi, sari, visitor = people
    path = opened(budi)
    for b in (budi, visitor):
        page = b.get("/").text
        assert page.count(f'href="{path}"') == 1 and ("Go on with your game" in page) == (b is budi)
    page = budi.get(path).text
    assert page.count("data-has=") == 4 and page.index('id="score"') < page.index('data-live="after"')
    assert "data-has=" not in visitor.get(path).text and "Table opened by" in visitor.get(path).text and page.count("Table opened by") == 1
    budi.submit(f"{path}/end", ended="1")
    assert path not in budi.get("/").text


def test_drawing_lots_for_the_seats(browser, monkeypatch):
    names = ["Ani", "Budi", "Citra", "Dewi"]
    assert casual.drawn(names, "no") == casual.drawn(names, "nonsense") == names
    east = {tuple(casual.drawn(names, "east")) for _ in range(300)}
    assert east == {(*names[n:], *names[:n]) for n in range(4)}      # everyone can be East, and the order around the table stays
    assert len({tuple(casual.drawn(names, "all")) for _ in range(2000)}) == 24
    b = browser("budi")
    browser("sari")
    monkeypatch.setattr(casual, "drawn", lambda names, draw: list(reversed(names)) if draw == "all" else list(names))
    written = {f"seat{n}": name for n, name in enumerate(names)}
    page = b.get(b.submit("/play/new", ruleset="riichi", draw="all", **written).headers["location"]).text
    assert "The lots are drawn: East Dewi, South Citra, West Budi, North Ani</p>" in page
    assert "The lots are drawn" not in b.get(b.submit("/play/new", ruleset="riichi", **written).headers["location"]).text
    assert 'value="no" checked' in b.get("/play/new").text
    path = b.submit("/play/new", ruleset="riichi", draw="all", **written).headers["location"]
    assert 'value="all" checked' in b.get("/play/new").text          # the next table starts with the same choice
    visitor = browser()
    seen = "The lots were drawn: East Dewi, South Citra, West Budi, North Ani"
    assert seen in visitor.get(path).text and "Lots were drawn for the seats" in visitor.get(path).text
    assert "players or their seats were changed" not in visitor.get(path).text
    b.submit(f"{path}/seats", **written)                             # moving people before the first hand can be seen, too
    assert seen in visitor.get(path).text and "After: Ani, Budi, Citra, Dewi" in visitor.get(path).text
    again = b.submit("/play/new", ruleset="riichi", draw="east", **written | {"seat1": ""})
    assert again.status_code == 400 and 'value="east" checked' in again.text


def test_managing_is_apart_from_scoring(browser):
    budi = browser("budi")
    path = opened(budi, ["@budi", "Sari", "Pak Joko", "Dewi"])
    page = budi.get(path).text
    form, manage, hands = page.index('id="score"'), page.index('id="manage"'), page.index('data-live="hands"')
    assert form < page.index("</form>", form) < manage < hands
    inside = page[manage:hands]
    for action in ("name", "seats", "delete", "end"):
        assert f'action="{path}/{action}"' in inside and page.count(f'action="{path}/{action}"') == 1
    assert inside.index("Yes, end the game") > inside.index("Delete the game") and 'class="ending"><summary>' in inside
    assert 'id="manage"' not in browser().get(path).text and 'id="counted"' in page


def test_the_pot(browser):
    """What has to lie on the table: the riichi bets that nobody has won yet."""
    b = browser("budi")
    browser("sari")
    path = opened(b, ruleset="riichi", length="east")

    def pot():
        found = re.search(r'<div class="pot">(.*?)</div>', b.get(path).text, re.S)
        return " ".join(re.sub(r"<.*?>", " ", found[1]).split()) if found else None
    assert pot().startswith("Pot 0 points Riichi in this hand")
    send(b, path, 1, winner=None, riichi=[1, 2], tenpai=[0, 1, 2])
    assert pot().startswith("Pot 2000 points 2 riichi bets on the table Riichi in this hand is added when the hand is entered. Counters (honba) +300 points 1 counter × 300.")
    send(b, path, 2, winner=None, riichi=[0], tenpai=[0])
    assert pot().startswith("Pot 3000 points 3 riichi bets") and "+600 points 2 counters × 300." in pot() and "pays all 600." in pot() and "others pays 200." in pot()
    send(b, path, 3, winner=1, discarder=2, riichi=[], han=1, fu=30)
    assert pot().startswith("Pot 0 points Riichi in this hand")
    for n in range(4, 7):
        send(b, path, n, winner=None, riichi=[3] if n == 6 else [], tenpai=[3] if n == 6 else [])
    assert pot().startswith("Pot 1000 points 1 riichi bet on")       # the last East was tenpai and stays
    send(b, path, 7, winner=None, riichi=[2], tenpai=[2])
    assert pot() == "Pot 2000 points 2 riichi bets on the table It goes to whoever is first when the game ends."
    assert 'class="pot"' not in b.get(opened(b, ruleset="mcr")).text


def test_hands_and_changes_are_folded(browser):
    """Closed at first, with how many there are. They stay open while the page updates itself: see Site.refresh."""
    b = browser("budi")
    browser("sari")
    page = b.get(opened(b)).text
    for name in ("hands", "changes"):
        assert f'<details class="folds" id="{name}" data-keep><summary>' in page
    path = opened(b)
    with SessionLocal() as db:
        who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
    assert send(b, path, 1, who=who, **WIN).status_code == 200
    box = b.get(path).text.split('id="hands"')[1].split('id="changes"')[0]
    assert '<h2>Hands</h2><span class="count">1</span>' in box and "Hand 1" in box and box.count("<details") == 2 and box.count("</details>") == 2


def test_tints(browser):
    """The more points, the more vivid. Whoever discarded the winning tile has a border, also if they lose nothing."""
    from mahjongnet import grand
    assert [grand.tint(n, "riichi") for n in (0, 1000, 2000, 7900, 8000, 32_000)] == ["", "gain1", "gain2", "gain3", "gain4", "gain5"]
    assert grand.tint(-32_000, "riichi") == "loss5" and all(list(steps) == sorted(steps) and len(steps) == 4 for steps in grand.STEPS.values())

    def boxes(rules, **hand):
        path = opened(b, ruleset=rules)
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
        assert send(b, path, 1, who=who, **hand).status_code == 200
        return re.findall(r'<div class="([^"]*)"><span class="who">', b.get(path).text.split('id="hands"')[1])
    b = browser("budi")
    browser("sari")
    assert boxes("orama-108", winner=0, discarder=1, points=8) == ["gain2", " threw", "gain1", "gain1"]
    assert boxes("zung-jung", winner=0, discarder=1, points=160) == ["gain5", "loss5 threw", "loss1", "loss1"]
    assert boxes("zung-jung", winner=2, discarder=None, points=5) == ["loss1", "loss1", "gain1", "loss1"]
    assert boxes("riichi", winner=None, riichi=[], tenpai=[]) == ["", "", "", ""]
