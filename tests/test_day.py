"""The day of a tournament: check-in, entry fees, calling a referee, printing and spreadsheets."""

import io
import re
import zipfile
from xml.etree import ElementTree

from sqlalchemy import select

from mahjongnet import workbook
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Tournament

from test_play import WIN, Event, send
from test_web import a_club, a_tournament


def people():
    with SessionLocal() as db:
        return {e.name: e for e in db.scalars(select(Entry))}


def door(boss, path):
    assert boss.submit(f"{path}/check-in", open="yes").status_code == 303
    with SessionLocal() as db:
        return f"/here/{db.scalar(select(Tournament)).check_in}"


def test_checking_in(browser):
    browser("admin1")
    boss, guest, other = browser("budi"), browser(), browser()
    a_club(boss)
    path = a_tournament(boss, 5)
    ids = {name: e.id for name, e in people().items()}
    assert guest.get(f"{path}/check-in").status_code == 303 and guest.get("/here/").status_code == 404 and guest.get("/here/nothing").status_code == 404
    here = door(boss, path)
    assert here in boss.get(f"{path}/check-in").text and "Scan this when you arrive" in guest.get(f"{path}/screen").text
    assert "Player 3" in guest.get(here).text
    assert guest.submit(here, entry=ids["Player 3"]).headers["location"] == here
    assert people()["Player 3"].came_at and "Player 3, you&#39;re checked in." in guest.get(here).text and "✓ Player 3" in guest.get(f"{path}/screen").text
    other.submit(here, undo=ids["Player 3"])                         # not from another phone
    assert people()["Player 3"].came_at
    guest.submit(here, undo=ids["Player 3"])
    assert not people()["Player 3"].came_at
    assert guest.submit(here, entry=999).status_code == 409

    boss.submit(f"{path}/check-in", came=ids["Player 1"])
    boss.submit(f"{path}/check-in", came=ids["Player 1"])            # two people tap it
    assert people()["Player 1"].came_at
    assert "4 people haven&#39;t checked in yet: Player 2, Player 3, Player 4, Player 5." in boss.get(path).text
    boss.submit(f"{path}/check-in", open="no")
    assert guest.submit(here, entry=ids["Player 2"]).status_code == 409 and "isn&#39;t open" in guest.get(here).text
    boss.submit(f"{path}/check-in", came=ids["Player 2"])            # organizers still can
    boss.submit(f"{path}/check-in", away=ids["Player 1"])
    assert people()["Player 2"].came_at and not people()["Player 1"].came_at
    assert door(boss, path) == here                                  # a poster stays right


def test_checking_in_with_an_account(browser):
    browser("admin1")
    boss, sari = browser("budi"), browser("sari")
    a_club(boss)
    path = a_tournament(boss, 4)
    boss.submit(f"{path}/players", names="@sari")
    assert "I&#39;m here" not in sari.get(path).text and sari.submit(f"{path}/here").status_code == 409
    here = door(boss, path)
    assert "I&#39;m here: sari" in sari.get(here).text and "I&#39;m here" in sari.get(path).text
    assert sari.submit(f"{path}/here").status_code == 303 and people()["sari"].came_at and "You&#39;re checked in." in sari.get(path).text
    sari.submit(here, undo=people()["sari"].id)
    assert not people()["sari"].came_at
    assert browser("wei").submit(f"{path}/here").status_code == 409


def test_leaving_out_who_is_missing(browser):
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = a_tournament(boss, 0, places="4", signup="anyone")
    for n in range(1, 8):
        browser().submit(f"{path}/sign-up", name=f"Player {n}")
    ids = {name: e.id for name, e in people().items()}
    assert boss.submit(f"{path}/leave-out").status_code == 409       # nobody has checked in, so it isn't used
    for name in ("Player 1", "Player 2", "Player 3", "Player 6"):
        boss.submit(f"{path}/check-in", came=ids[name])
    boss.submit(f"{path}/round/1/draw", seating="random")
    assert boss.submit(f"{path}/leave-out").status_code == 303
    kinds = {name: e.kind for name, e in people().items()}
    assert kinds == {**dict.fromkeys(("Player 1", "Player 2", "Player 3", "Player 6"), "player"), "Player 4": "withdrawn", "Player 5": "waiting", "Player 7": "waiting"}
    assert boss.get(f"{path}/round/1").status_code == 404            # it was drawn with somebody who isn't there
    boss.submit(f"{path}/round/1/draw", seating="random")
    boss.submit(f"{path}/round/1/start")
    boss.submit(f"{path}/check-in", away=ids["Player 1"])
    assert boss.submit(f"{path}/leave-out").status_code == 409       # they're playing


def test_entry_fees(browser):
    browser("admin1")
    boss, referee, guest = browser("budi"), browser("wasit"), browser()
    a_club(boss)
    boss.submit("/c/jakarta/people", username="wasit", role="referee")
    path = a_tournament(boss, 4)
    assert "Entry fee" not in guest.get(path).text and ">Paid<" not in boss.get(f"{path}/check-in").text
    path = a_tournament(boss, 4, fee="Rp50.000")
    with SessionLocal() as db:
        first = db.scalars(select(Entry).order_by(Entry.id.desc())).first()
    assert "Entry fee: Rp50.000" in guest.get(path).text and ">Paid<" in boss.get(f"{path}/check-in").text
    boss.submit(f"{path}/check-in", paid=first.id)
    assert "Paid to budi" in boss.get(f"{path}/check-in").text and "1/4" in boss.get(f"{path}/check-in").text
    page = referee.get(f"{path}/check-in").text                      # who has paid is between them and the organizers
    assert ">Here<" in page and "Paid" not in page and "Paid" not in guest.get(path).text
    assert referee.submit(f"{path}/check-in", unpaid=first.id).status_code == 403
    assert "Paid" in book(boss, path)["Players"][0] and "Paid" not in book(referee, path)["Players"][0]
    boss.submit(f"{path}/check-in", unpaid=first.id)
    assert "Paid to" not in boss.get(f"{path}/check-in").text


def test_calling_a_referee(browser):
    event = Event(browser)
    table, player, guest = event.table(), browser(), browser()
    assert "Call a referee" not in guest.get(table).text and guest.submit(f"{table}/call").status_code == 403
    player.get(f"/t/{event.codes[1]}")
    assert "Call a referee" in player.get(table).text
    for _ in range(2):
        assert player.submit(f"{table}/call").status_code == 303
    assert "A referee has been called." in player.get(table).text
    for page in (event.path, f"{event.path}/round/1", event.table(2)):
        assert event.boss.get(page).text.count("Table 1 needs a referee") == 1
        assert "needs a referee" not in guest.get(page).text
    assert guest.submit(f"{table}/answer", done="1").status_code == 403 and player.submit(f"{table}/answer").status_code == 403
    assert event.boss.submit(f"{table}/answer", back="round").headers["location"] == f"{event.path}/round/1"
    assert "budi is on the way." in player.get(table).text
    event.boss.submit(f"{table}/answer", done="1")
    assert "needs a referee" not in event.boss.get(event.path).text and "Call a referee" in player.get(table).text
    player.submit(f"{table}/call")
    player.submit(f"{table}/answer", done="1")                       # it's solved already
    assert "needs a referee" not in event.boss.get(event.path).text
    player.submit(f"{table}/call")
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    assert "needs a referee" not in event.boss.get(event.path).text and player.submit(f"{table}/call").status_code == 403


def test_calling_with_an_account(browser):
    """Whoever is logged in and sits there doesn't have to scan the code."""
    browser("admin1")
    boss, sari = browser("budi"), browser("sari")
    a_club(boss)
    path = a_tournament(boss, 3)
    boss.submit(f"{path}/players", names="@sari")
    boss.submit(f"{path}/round/1/draw", seating="random")
    boss.submit(f"{path}/round/1/start")
    page = sari.get(f"{path}/round/1/table/1").text
    assert "Call a referee" in page and "Who are you?" not in page
    assert sari.submit(f"{path}/round/1/table/1/call").status_code == 303


def book(b, path):
    """What's in the spreadsheet: the rows of each sheet."""
    answer = b.get(f"{path}/results.xlsx")
    assert answer.status_code == 200 and "attachment" in answer.headers["content-disposition"]
    return read(answer.content)


def read(data):
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            ElementTree.fromstring(z.read(name))
        names = [s.get("name") for s in ElementTree.fromstring(z.read("xl/workbook.xml")).iterfind(".//m:sheet", ns)]
        return {name: [["".join(c.itertext()) for c in row] for row in ElementTree.fromstring(z.read(f"xl/worksheets/sheet{n}.xml")).iterfind(".//m:row", ns)]
                for n, name in enumerate(names, 1)}


def test_spreadsheet(browser):
    event = Event(browser)
    assert browser().get(f"{event.path}/results.xlsx").status_code == 303
    assert send(event.boss, event.table(), **WIN).status_code == 200
    found = book(event.boss, event.path)
    assert list(found) == ["Results", "Tables", "Hands", "Players"] and len(found["Results"]) == len(found["Tables"]) == len(found["Players"]) == 9
    [_, hand] = found["Hands"]
    assert hand[:3] == ["1", "1", "1"] and hand[5:] == ["70", "210", "-160", "-25", "-25"] and hand[3:5] == [row[4] for row in found["Tables"][1:3]]
    assert found["Results"][1][0] == "1" and found["Results"][1][4] == "210"


def test_workbook():
    names = ["=1+1", "Ani & \"Budi\" <b>", "a\x00\x0bb\ud800", "名前"]
    assert read(workbook.make([("A/B", [["Name"], *([n] for n in names)]), ("Other", [["x", "y"], [None, 1.5]])])) == {
        "A B": [["Name"], ["=1+1"], ["Ani & \"Budi\" <b>"], ["ab"], ["名前"]], "Other": [["x", "y"], ["1.5"]]}
    assert [workbook._column(n) for n in (0, 25, 26, 51, 52, 701, 702)] == ["A", "Z", "AA", "AZ", "BA", "ZZ", "AAA"]


def test_printing(browser):
    event = Event(browser, 9)
    assert browser().get(f"{event.path}/print").status_code == 303
    assert "/print/names?round=1" in event.boss.get(f"{event.path}/print").text
    pages = {what: event.boss.get(f"{event.path}/print/{what}?round=1").text for what in ("names", "tables", "sheets", "blank", "results")}
    assert "Sits out" in pages["names"] and [pages["names"].index(f"Player {n}<") for n in range(1, 10)] == sorted(pages["names"].index(f"Player {n}<") for n in range(1, 10))
    assert "Sitting out" in pages["tables"] and pages["sheets"].count('class="sheet-of"') == 2 and pages["blank"].count('class="sheet-of"') == 1
    assert len(re.findall(r'<th scope="row">\d+</th>', pages["sheets"])) == 16
    signing = event.boss.get(f"{event.path}/print/sign-in").text
    listed = re.findall(r"<strong>(Player \d)</strong>", signing)
    assert len(listed) == 9 and listed == sorted(listed) and "Signature" in signing
    for wrong in ("names", "names?round=99", "nothing"):
        assert event.boss.get(f"{event.path}/print/{wrong}").status_code == 404


def test_printing_planned_rounds(browser):
    """What's printed ahead is how the rounds are drawn later."""
    browser("admin1")
    boss = browser("budi")
    a_club(boss)
    path = a_tournament(boss, 12, rounds="3")
    assert "Draw the first round before you print" in boss.get(f"{path}/print").text
    before = boss.get(f"{path}/print/all").text                      # empty forms, with nobody's name on the score sheets
    assert before.count('class="sheet-of"') == 9 and before.count("Player 7<") == 1
    boss.submit(f"{path}/round/1/draw", seating="random")
    page = boss.get(f"{path}/print").text
    assert "Draw the first round" not in page and "/print/sheets?round=3" in page and "Planned" in page
    everything = boss.get(f"{path}/print/all").text
    assert everything.count('class="sheet-of"') == 9 and everything.count("Player 7<") == 1 + 3 * 3
    seats = lambda n: re.findall(r'class="number">(\d+)<', boss.get(f"{path}/print/tables?round={n}").text)
    ahead = {n: seats(n) for n in (2, 3)}
    assert all(sorted(map(int, found)) == list(range(1, 13)) for found in ahead.values())
    for n in (1, 2, 3):
        if n > 1:
            boss.submit(f"{path}/round/{n}/draw", seating="random")
            assert seats(n) == ahead[n]
        boss.submit(f"{path}/round/{n}/start")
        boss.submit(f"{path}/round/{n}/close")
