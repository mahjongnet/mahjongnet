"""Tournaments that are open to people from other servers, and leaderboards together with them."""

import re
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from conftest import PASSWORD
from mahjongnet import elsewhere, partners, push
from mahjongnet.ap import net, remote
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
from mahjongnet.models import Entry, Partner, RemoteActor, SignUp, Tournament
from test_federation import Server, count, finished, queued, soon, there  # noqa: F401
from test_web import RULES


def a_tournament(b, n=0, **values):
    path = b.submit("/c/jakarta/new", **RULES | {"signup": "accounts", "elsewhere": "yes"} | values).headers["location"].removesuffix("/players")
    if n:
        b.submit(f"{path}/players", names="\n".join(f"Player {i}" for i in range(1, n + 1)))
    return path


def log_in(there, name):  # noqa: F811
    there.b.submit("/login", username=name, password=PASSWORD)
    return there.b


def a_join(there, path, kind="Join", who="tuti", number=1):  # noqa: F811
    me = f"{there.base}/u/{who}"
    return {"id": f"{me}/{kind}/{number}", "type": kind, "actor": me, "object": f"https://here.example{path}"}


# ---- people from elsewhere here -------------------------------------------------------------------


def test_joining(there):  # noqa: F811
    b = log_in(there, "budi")
    path = a_tournament(b, 3)
    assert there.send(b, a_join(there, path)) == 202
    assert there.send(b, a_join(there, path, number=2)) == 202       # their server isn't sure whether it arrived
    first, again = queued("Accept")
    assert first["mahjongState"] == "player" and first["object"]["id"] == f"{there.base}/u/tuti/Join/1" and first["actor"] == "https://here.example/c/jakarta"
    page = b.get(path).text
    assert page.count(f'href="{there.base}/u/tuti"') == 1 and "other.example" in page
    event = b.get(path, headers={"Accept": "application/activity+json"}).json()
    about = event["mahjongTournament"]
    assert about["players"] == [{"actor": f"{there.base}/u/tuti", "state": "player"}] and about["signup"] is True and about["drawn"] is False
    assert there.send(b, a_join(there, path, "Leave")) == 202 and count(Entry) == 3
    there.send(b, a_join(there, path))
    b.submit(f"{path}/round/1/draw", seating="random")
    there.send(b, a_join(there, path, "Leave"))
    assert count(Entry) == 4                                         # too late
    b.submit(f"{path}/round/1/start")
    (one,) = b.get(path, headers={"Accept": "application/activity+json"}).json()["mahjongTournament"]["players"]
    assert (one["round"], one["table"]) == (1, 1)


def test_not_joining(there):  # noqa: F811
    b = log_in(there, "budi")
    closed, private = a_tournament(b, signup="closed"), a_tournament(b, elsewhere="no")
    for n, path in enumerate((closed, private)):
        assert there.send(b, a_join(there, path, number=n)) == 202
    assert [one["type"] for one in queued()] == ["Reject", "Reject"] and count(Entry) == 0
    assert there.send(b, a_join(there, "/tournament/99")) == 404 and there.send(b, a_join(there, "/c/jakarta")) == 404
    there.person("eko")
    there.keys[f"{there.base}/u/eko"] = there.keys[f"{there.base}/u/tuti"]
    assert there.send(b, a_join(there, a_tournament(b), who="eko")) == 401


def test_waiting_and_names(there):  # noqa: F811
    b = log_in(there, "budi")
    path = a_tournament(b, 3, places="4")
    b.submit(f"{path}/players", names="<b>tuti</b>")
    there.send(b, a_join(there, path))
    assert queued("Accept")[0]["mahjongState"] == "waiting"
    with SessionLocal() as db:
        assert db.scalar(select(Entry.name).where(Entry.actor_id.is_not(None))) == "<b>tuti</b> (@tuti@other.example)"


def test_the_way_home(there):  # noqa: F811
    b = log_in(there, "budi")
    path = a_tournament(b)
    b.submit("/logout")
    assert "I have an account on another MahjongNet server" in b.get(path).text
    page = b.submit(f"{path}/elsewhere", address="@tuti@Other.example").text
    assert f'href="https://other.example/elsewhere?url=https%3A%2F%2Fhere.example%2Ftournament%2F{path[-1]}"' in page
    assert b.submit(f"{path}/elsewhere", address="@budi@here.example").headers["location"].startswith("/login")
    for wrong in ("", "tuti", "@tuti", "@tu ti@other.example", "@tuti@localhost", "@tuti@other.example:81", "javascript:x@y"):
        assert b.submit(f"{path}/elsewhere", address=wrong).status_code == 400, wrong


def test_blocking_their_server(there):  # noqa: F811
    from mahjongnet import accounts, following
    b = log_in(there, "budi")
    path = a_tournament(b, 3)
    there.send(b, a_join(there, path))
    with SessionLocal() as db:
        db.add(Partner(domain="other.example"))
        db.commit()
        following.block(db, accounts.find(db, "budi"), "other.example", "", True)
        assert db.scalar(select(Entry.actor_id).where(Entry.name == "tuti")) is None and db.get(Partner, "other.example") is None and db.scalar(select(RemoteActor)) is None
    assert count(Entry) == 4 and b.get(path).status_code == 200


# ---- people from here elsewhere -------------------------------------------------------------------

EVENT = "https://other.example/tournament/5"


def an_event(there, **about):  # noqa: F811
    club = there.person("klub", type="Group")
    there.things[EVENT] = {"id": EVENT, "type": "Event", "name": "Piala <b>Lain</b>", "attributedTo": club, "location": {"type": "Place", "name": "Aula"},
                           "mahjongTournament": {"date": (date.today() + timedelta(days=7)).isoformat(), "time": "10:00", "ruleset": "zung-jung", "signup": True, "drawn": False,
                                                 "finished": False, "of": 0, "players": [], **about}}
    return club


def change(there, state=None, **about):  # noqa: F811
    there.things[EVENT]["mahjongTournament"] |= about | ({"players": [{"actor": "https://here.example/u/sari", **state}]} if state else {})
    with SessionLocal() as db:
        elsewhere.refresh(db, EVENT)
        return db.scalar(select(SignUp.state))


def signed_up(there, answer="Accept", **more):  # noqa: F811
    club, b = an_event(there), log_in(there, "sari")
    page = b.submit("/elsewhere", url=EVENT).headers["location"]
    (join,) = queued("Join")
    if answer:
        assert there.send(b, {"id": f"{club}/answer/1", "type": answer, "actor": club, "object": join, **more}) == 202
    return b, page


def test_signing_up_elsewhere(there):  # noqa: F811
    an_event(there)
    b = log_in(there, "sari")
    page = b.get("/elsewhere", params={"url": EVENT}).text
    assert "Piala" in page and "<b>Lain" not in page and "10:00" in page and "You sign up as Sari" in page and count(SignUp) == 0
    path = b.submit("/elsewhere", url=EVENT).headers["location"]
    assert b.submit("/elsewhere", url=EVENT).headers["location"] == path and len(queued("Join")) == 1
    (join,) = queued("Join")
    assert join["actor"] == "https://here.example/u/sari" and join["object"] == EVENT
    assert "has been asked" in b.get(path).text
    stranger = there.person("nakal", type="Group")
    there.send(b, {"id": f"{stranger}/1", "type": "Accept", "actor": stranger, "object": join})
    assert "has been asked" in b.get(path).text                      # it wasn't theirs to accept
    there.send(b, {"id": f"{there.base}/u/klub/1", "type": "Accept", "actor": f"{there.base}/u/klub", "object": join, "mahjongState": "player"})
    assert "on the list" in b.get(path).text and path in b.get("/").text and path in b.get("/elsewhere").text
    log_in(there, "budi")
    assert b.get(path).status_code == 404 and path not in b.get("/elsewhere").text


def test_closed_elsewhere(there):  # noqa: F811
    an_event(there, signup=False)
    b = log_in(there, "sari")
    assert "Sign-up for this tournament is closed" in b.get("/elsewhere", params={"url": EVENT}).text
    assert b.submit("/elsewhere", url=EVENT).status_code == 403 and count(SignUp) == 0
    for wrong in ("nonsense", "https://other.example/u/tuti", "https://other.example/tournament/6", "https://nowhere.example/tournament/1"):
        assert b.get("/elsewhere", params={"url": wrong}).status_code == 400
    assert b.get("/elsewhere", params={"url": "https://here.example/tournament/1"}).headers["location"] == "/tournament/1"


def test_refused(there):  # noqa: F811
    b, page = signed_up(there, "Reject")
    assert "accept it" in b.get(page).text and page not in b.get("/").text
    assert b.submit("/elsewhere", url=EVENT).status_code == 303 and len(queued("Join")) == 2                                   # another try


def test_not_coming(there):  # noqa: F811
    b, page = signed_up(there)
    change(there, {"state": "player"}, drawn=True)
    assert b.submit(f"{page}/leave").status_code == 409
    change(there, {"state": "player"}, drawn=False)
    b.submit(f"{page}/leave")
    assert count(SignUp) == 0 and queued("Leave")[0]["object"] == EVENT


def test_news(there, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(push, "tell", lambda db, people, kind, say, path, **more: told.append((kind, *say())))
    b, page = signed_up(there, mahjongState="waiting")
    assert "on the waiting list" in b.get(page).text
    assert change(there, {"state": "waiting"}) == "waiting" and told == []
    assert change(there, {"state": "player"}) == "player" and "now you have a place" in told.pop()[2]
    change(there, time="11:00")
    assert "11:00" in told.pop()[2]
    for _ in range(2):
        change(there, {"state": "player", "round": 1, "table": 3}, signup=False, drawn=True)
    assert told == [("table", "Piala <b>Lain</b>", "You play at table 3")] and f"{EVENT}/round/1/table/3" in b.get(page).text
    told.clear()
    change(there, {"state": "player", "rank": 2}, finished=True, of=16)
    assert "Place 2 of 16" in b.get(page).text and "Place 2 of 16" in b.get("/elsewhere").text and page not in b.get("/").text and told == []


def test_it_is_gone(there):  # noqa: F811
    b, page = signed_up(there)
    del there.things[EVENT]
    with SessionLocal() as db:
        elsewhere.refresh(db, EVENT)
    assert "Not on the list any more" in b.get(page).text and page not in b.get("/").text


def test_when_it_is_asked(there):  # noqa: F811
    signed_up(there)
    def asked(ago, day):
        with SessionLocal() as db:
            row = db.scalar(select(SignUp))
            row.looked_at, row.date = row.looked_at - ago, (date.today() + timedelta(days=day)).isoformat()
            there.things[EVENT]["mahjongTournament"]["date"] = row.date
            db.commit()
            there.asked.clear()
            elsewhere.refresh_all(db)
        return EVENT in there.asked
    change(there, {"state": "player"})
    assert not asked(timedelta(minutes=3), 7) and asked(timedelta(hours=13), 7) and asked(timedelta(minutes=3), 0) and not asked(timedelta(minutes=1), 0)
    assert not asked(timedelta(days=2), -20)


# ---- leaderboards ---------------------------------------------------------------------------------


def their_points(there, **people):  # noqa: F811
    address = f"{there.base}/ap/leaderboards"
    there.things[address] = {"id": address, "type": "Object", "name": "Klub Lain", "mahjongLeaderboards": {"zung-jung": [
        {"actor": who.replace("_", there.base + "/u/", 1) if who.startswith("_") else f"https://here.example/u/{who}", "name": who.strip("_").title(), "casual": {"points": n, "played": 1}} for who, n in people.items()]}}


def test_a_leaderboard_together(there):  # noqa: F811
    from mahjongnet import accounts
    b = log_in(there, "budi")
    finished(b, club="jakarta")
    own = b.get("/ap/leaderboards").json()["mahjongLeaderboards"]["zung-jung"]
    points = {one["actor"].rsplit("/", 1)[-1]: one["casual"]["points"] for one in own}
    assert set(points) == {"budi", "sari"}                           # no guests
    assert "With other servers" not in b.get("/leaderboard").text
    their_points(there, budi=1000, _tuti=700, nobody=5000)
    with SessionLocal() as db:
        assert partners.add(db, accounts.find(db, "budi"), "https://other.example/leaderboard").error == ""
        lines = partners.board(db, "zung-jung").lines
        assert [(line.name, line.total, line.games) for line in lines[:2]] == [("Budi", points["budi"] + 1000, 2), ("Tuti", 700, 1)] and "Nobody" not in [line.name for line in lines]
    page = b.get("/leaderboard?players=together").text
    assert "Klub Lain" in page and f'href="{there.base}/u/tuti"' in page and "Tuti" not in b.get("/leaderboard").text
    b.submit("/settings/following")                                  # doesn't want to be followed
    assert "budi" not in b.get("/ap/leaderboards").text and "Budi" not in b.get("/leaderboard?players=together").text.split("<tbody>")[1].split("</tbody>")[0]
    del there.things[f"{there.base}/ap/leaderboards"]
    with SessionLocal() as db:
        partners.refresh(db, db.get(Partner, "other.example"))
        partner = db.get(Partner, "other.example")
        assert partner.error and partner.data                        # what was known stays


@pytest.mark.parametrize("sent", [None, [], {"zung-jung": 5}, {"zung-jung": [1, {}, {"actor": "x"}, {"actor": "https://a.example/u/b", "casual": {"points": "9", "played": 1}},
                                                                             {"actor": "https://a.example/u/b", "casual": {"points": 1e300, "played": 1}}]}, {"chess": []}])
def test_nonsense(there, sent):  # noqa: F811
    from mahjongnet import accounts
    their_points(there)
    there.things[f"{there.base}/ap/leaderboards"]["mahjongLeaderboards"] = sent
    with SessionLocal() as db:
        assert not partners.add(db, accounts.find(db, "budi"), "other.example").data


def test_only_admins_choose(there):  # noqa: F811
    b = log_in(there, "sari")
    assert b.submit("/admin/servers/partners", domain="other.example", on="1").status_code == 403 and count(Partner) == 0


# ---- two real ones --------------------------------------------------------------------------------


def test_two_servers(tmp_path):
    one, two = Server(tmp_path, "one"), Server(tmp_path, "two")
    try:
        budi, sari = one.person("budi"), two.person("sari")
        budi.submit("/new-club", title="Klub Jakarta", name="jakarta")
        path = a_tournament(budi, 3, date=date.today().isoformat())
        guest = httpx.Client(base_url=one.base, timeout=30)
        token = re.search(r'name="csrf" value="([^"]+)"', guest.get("/").text)[1]
        way = re.search(r'class="button wide" href="([^"]+)"', guest.post(f"{path}/elsewhere", data={"csrf": token, "address": f"@sari@{two.domain}"}).text)[1]
        assert way.startswith(two.base) and "You sign up as sari" in sari.get(way.replace("&amp;", "&")).text
        mine = sari.submit("/elsewhere", url=f"{one.base}{path}").headers["location"]
        soon(lambda: "on the list" in sari.get(mine).text)
        assert f"{two.base}/u/sari" in budi.get(path).text
        budi.submit(f"{path}/round/1/draw", seating="random")
        budi.submit(f"{path}/round/1/start")
        soon(lambda: "You play at table 1" in sari.get(mine).text, 45)

        budi.submit("/admin", password=PASSWORD, next="/")
        assert budi.submit("/admin/servers/partners", domain=two.domain, on="1").status_code == 303
        assert "With other servers" in budi.get("/leaderboard").text
    finally:
        one.stop()
        two.stop()
    for name in ("one", "two"):
        assert "Traceback" not in (tmp_path / f"{name}.log").read_text(errors="replace")


def test_averages_together(there):  # noqa: F811
    """Only with servers that say how many hands their points are from."""
    from mahjongnet import accounts
    b = log_in(there, "budi")
    their_points(there, _tuti=700, _oki=900)
    people = there.things[f"{there.base}/ap/leaderboards"]["mahjongLeaderboards"]["zung-jung"]
    people[0]["casual"]["hands"] = 20
    with SessionLocal() as db:
        partners.add(db, accounts.find(db, "budi"), "other.example")
        lines = partners.board(db, "zung-jung", average=True).lines
        assert [(line.name, line.rank, line.value("total", True)) for line in lines] == [("Tuti", 1, 35.0), ("Oki", None, None)]
        assert [line.name for line in partners.board(db, "zung-jung").lines] == ["Oki", "Tuti"]
    finished(b, club="jakarta")
    assert all(one["casual"]["hands"] > 0 for one in b.get("/ap/leaderboards").json()["mahjongLeaderboards"]["zung-jung"])


def test_riichi_averages_together(there):  # noqa: F811
    """Only with servers that say what the points are without uma and oka."""
    from mahjongnet import accounts
    log_in(there, "budi")
    their_points(there, _tuti=17_000, _oki=16_000)
    boards = there.things[f"{there.base}/ap/leaderboards"]["mahjongLeaderboards"]
    people = boards["riichi"] = boards.pop("zung-jung")
    people[0]["casual"] |= {"hands": 20, "table": 2000}
    people[1]["casual"] |= {"hands": 20}
    with SessionLocal() as db:
        partners.add(db, accounts.find(db, "budi"), "other.example")
        lines = partners.board(db, "riichi", average=True).lines
        assert [(line.name, line.rank, line.total, line.value("total", True)) for line in lines] == [("Tuti", 1, 17_000, 100.0), ("Oki", None, 16_000, None)]


def test_riichi_points_without_uma_are_told(there):  # noqa: F811
    from test_rankings import send
    from test_casual import opened
    from mahjongnet.models import CasualGame
    b = log_in(there, "budi")
    path = opened(b, ["@budi", "Ani", "Joko", "Dewi"], ruleset="riichi", uma="30-10", oka="20")
    with SessionLocal() as db:
        who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
    assert send(b, path, 1, who=who, winner=0, discarder=None, han=1, fu=30, riichi=[]).status_code == 200
    b.submit(f"{path}/end", ended="1")
    assert b.get("/ap/leaderboards").json()["mahjongLeaderboards"]["riichi"][0]["casual"] == {"points": 46_500, "played": 1, "hands": 1, "table": 1500}
