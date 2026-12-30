"""Following, here and between two real servers, and what strangers can't do."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from conftest import PASSWORD

from mahjongnet.ap import net, outbound, signatures, worker
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, Delivery, Follow, Follower, RemoteActor, RemoteResult, Shared, User, utcnow
from mahjongnet.security import generate_keypair
from test_casual import opened, send
from test_play import WIN
from test_web import a_club

AP = {"Accept": "application/activity+json"}
FOUR = ["@budi", "@sari", "Joko", "Dewi"]


# ---- here

def finished(b, four=FOUR, **more):
    path = opened(b, four, **more)
    with SessionLocal() as db:
        seats = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
    assert send(b, path, 1, who=seats, **WIN).status_code == 200
    b.submit(f"{path}/end", ended="1")
    return path


def test_following_here(browser):
    b, sari, wei = browser("budi"), browser("sari"), browser("wei")
    b.submit("/new-club", title="Klub Jakarta", name="jakarta")
    path = finished(b, club="jakarta")
    assert "Follow clubs and players" in wei.get("/following").text and "/c/jakarta/follow" in wei.get("/c/jakarta").text
    assert wei.submit("/following", address="!jakarta").headers["location"] == "/c/jakarta" == wei.submit("/following", address="http://testserver/c/jakarta").headers["location"]
    assert wei.submit("/following", address="@sari@testserver").headers["location"] == "/u/sari"
    assert wei.submit("/following", address="nobody").status_code == 404
    for whom in ("/c/jakarta", "/u/sari", "/u/sari"):
        assert wei.submit(f"{whom}/follow", on="1").headers["location"] == whom
    page = wei.get("/following").text
    assert page.count(f'href="{path}"') == 1 and "You follow (2)" in page
    assert "Stop following" in wei.get("/u/sari").text and "Followers <strong>1<" in browser().get("/u/sari").text
    assert wei.submit("/u/wei/follow", on="1").status_code == 403 and "/u/wei/follow" not in wei.get("/u/wei").text
    sari.submit("/settings/following", followable="")
    assert "You follow (1)" in wei.get("/following").text and wei.submit("/u/sari/follow", on="1").status_code == 403
    wei.submit("/c/jakarta/follow", on="")
    assert path not in wei.get("/following").text
    assert browser().get("/following").status_code == 303
    wei.submit("/c/jakarta/follow", on="1")
    b.submit("/play/none/delete", sure="1")
    b.submit("/c/jakarta/delete", sure="1")                          # its followers don't keep it from being deleted
    assert browser().get("/c/jakarta").status_code == 404 and "You follow" not in wei.get("/following").text


# ---- strangers. Nothing is sent: what this server asks for is answered here

class There:
    """Another server, in this process."""

    def __init__(self, monkeypatch, host="other.example"):
        self.base, self.host, self.things = f"https://{host}", host, {}
        self.keys, self.asked = {}, []
        self.person("tuti")
        monkeypatch.setattr(settings, "base_url", "https://here.example")
        monkeypatch.setattr(net, "get", self.get)
        monkeypatch.setattr(worker.Worker, "start", lambda self: None)

    def person(self, name, **more):
        private, public = generate_keypair()
        me = f"{self.base}/u/{name}"
        self.keys[me] = private
        self.things[me] = {"id": me, "type": "Person", "preferredUsername": name, "name": f"<b>{name}</b>", "inbox": f"{me}/inbox", "outbox": f"{me}/outbox", "mahjongnet": 1,
                           "publicKey": {"id": f"{me}#main-key", "owner": me, "publicKeyPem": public}, **more}
        self.things[f"{me}/outbox"] = {"id": f"{me}/outbox", "type": "OrderedCollection", "orderedItems": []}
        return me

    def get(self, url, headers):
        self.asked.append(url)
        if url not in self.things:
            raise net.NetError("nothing", gone=True)
        return net.Answer(200, json.dumps(self.things[url]).encode(), url)

    def send(self, b, activity, signer=None, to="/inbox", change=lambda headers: None, body=None):
        signer = signer or activity["actor"]
        sent = json.dumps(activity).encode()
        headers = signatures.sign("POST", f"https://here.example{to}", f"{signer}#main-key", self.keys[signer], sent) | {"Content-Type": "application/activity+json"}
        change(headers)
        return b.post(to, content=body or sent, headers=headers).status_code


@pytest.fixture
def there(browser, monkeypatch):
    found = There(monkeypatch)
    found.b = browser()
    found.b.base_url = httpx.URL("https://here.example")
    from mahjongnet import accounts, clubs
    with SessionLocal() as db:
        budi = accounts.register(db, "budi", PASSWORD, "Budi")
        accounts.register(db, "sari", PASSWORD, "Sari")
        clubs.create(db, budi, "jakarta", "Klub Jakarta")
    return found


def count(kind):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(kind))


def queued(*kinds):
    with SessionLocal() as db:
        found = [json.loads(d.payload) for d in db.scalars(select(Delivery).order_by(Delivery.id))]
    return [one for one in found if one["type"] in kinds] if kinds else found


def test_profiles_leave_out_the_server(browser, monkeypatch):
    b = browser("budi")
    for page in (b.get("/u/budi").text, browser().get("/u/budi").text):
        assert '<p class="address">@budi</p>' in page and "@budi@" not in page
    assert "@budi@" not in b.get("/settings").text
    monkeypatch.setattr(type(settings), "federates", True)
    assert "@budi@testserver" in b.get("/settings").text             # for signing up on another server


def test_profiles_count_games(browser):
    b, _, _ = browser("budi"), browser("sari"), browser("wei")
    assert 'class="follows"' not in b.get("/u/budi").text            # nothing to count yet
    finished(b)
    assert "<span>Games <strong>1</strong></span>" in browser().get("/u/budi").text
    finished(b)
    assert "<span>Games <strong>2</strong></span>" in b.get("/u/budi").text


def test_who_follows_is_private(browser):
    browser("admin1")
    sari, wei, guest = browser("sari"), browser("wei"), browser()
    a_club(sari)
    assert 'class="follows"' not in sari.get("/u/sari").text         # nothing to show yet
    assert "Nobody follows you yet" in sari.get("/followers").text and "follow anybody yet" in sari.get("/following/list").text
    wei.submit("/u/sari/follow", on="1")
    wei.submit("/c/jakarta/follow", on="1")
    mine = wei.get("/u/wei").text
    assert 'href="/following/list">Following <strong>2</strong></a>' in mine and 'href="/followers">Followers <strong>0</strong></a>' in mine and "<span>Games <strong>0</strong></span>" in mine
    page = wei.get("/following/list").text
    assert 'href="/u/sari"' in page and 'href="/c/jakarta"' in page
    assert 'href="/followers">Followers <strong>1</strong></a>' in sari.get("/u/sari").text and 'href="/u/wei"' in sari.get("/followers").text
    for b in (guest, sari):                                          # others only see how many
        page = b.get("/u/wei").text
        assert "<span>Following <strong>2</strong></span>" in page and "/following/list" not in page
    assert "<span>Followers <strong>1</strong></span>" in wei.get("/u/sari").text and 'href="/u/wei"' not in guest.get("/u/sari").text
    assert guest.get("/followers").status_code == guest.get("/following/list").status_code == 303

    wei.submit("/settings/following", followable="1", hide_following="1")
    sari.submit("/settings/following", followable="1", hide_followers="1")
    assert "<span>Following <strong>–</strong></span>" in guest.get("/u/wei").text and "<span>Followers <strong>–</strong></span>" in wei.get("/u/sari").text
    assert "Following <strong>2<" not in guest.get("/u/wei").text and "Followers <strong>1<" not in wei.get("/u/sari").text
    assert "Following <strong>2<" in wei.get("/u/wei").text and "Followers <strong>1<" in sari.get("/u/sari").text
    assert "totalItems" not in guest.get("/ap/u/sari/followers", headers=AP).json() and guest.get("/ap/u/wei/followers", headers=AP).json()["totalItems"] == 0
    wei.submit("/settings/following", followable="1")
    assert "Following <strong>2<" in guest.get("/u/wei").text


def test_removing_a_follower(there, browser):
    b, wei, sari = there.b, browser(), browser()
    for one, name in ((b, "budi"), (wei, "wei"), (sari, "sari")):
        one.base_url = httpx.URL("https://here.example")
        if name == "wei":
            with SessionLocal() as db:
                from mahjongnet import accounts
                accounts.register(db, name, PASSWORD)
        assert one.submit("/login", username=name, password=PASSWORD).status_code == 303
    wei.submit("/u/budi/follow", on="1")
    assert there.send(b, a_follow(there, "u/budi")) == 202 and "Followers <strong>2<" in b.get("/u/budi").text
    page = b.get("/followers").text
    person, actor = re.search(r'name="person" value="(\d+)"', page)[1], re.search(r'name="actor" value="(\d+)"', page)[1]
    assert sari.submit("/followers", person=person).status_code == sari.submit("/followers", actor=actor).status_code == 404
    assert sari.submit("/followers", person="99").status_code == 404 and "Followers <strong>2<" in b.get("/u/budi").text
    assert b.submit("/followers", person=person).status_code == 303
    assert 'href="/u/wei"' not in b.get("/followers").text and 'action="/u/budi/follow"' in wei.get("/u/budi").text and "Stop following" not in wei.get("/u/budi").text
    b.submit("/followers", actor=actor)
    assert count(Follower) == 0 and [a["object"]["id"] for a in queued("Reject")] == [a_follow(there, "u/budi")["id"]] and "Nobody follows you yet" in b.get("/followers").text
    wei.submit("/u/budi/follow", on="1")                             # they can again
    assert "Followers <strong>1<" in b.get("/u/budi").text


def a_follow(there, whom="c/jakarta", who="tuti", number=1):
    me = f"{there.base}/u/{who}"
    return {"id": f"{me}/follow/{number}", "type": "Follow", "actor": me, "object": f"https://here.example/{whom}"}


def test_signed_requests(there):
    b, follow = there.b, a_follow(there)
    assert b.post("/inbox", json=follow).status_code == 401
    assert there.send(b, follow, body=json.dumps(follow | {"object": "https://here.example/u/budi"}).encode()) == 401
    assert there.send(b, follow, change=lambda h: h.update(Date="Mon, 28 Dec 2020 10:00:00 GMT")) == 401
    assert there.send(b, follow, change=lambda h: h.update(Signature=h["Signature"].replace("(request-target) ", ""))) == 401
    other = there.person("eko")
    assert there.send(b, follow, signer=other) == 401                # their key, but somebody else's name
    wrong = There.send
    there.keys[other], kept = there.keys[follow["actor"]], there.keys[other]
    assert wrong(there, b, a_follow(there, who="eko")) == 401
    there.keys[other] = kept
    assert count(Follower) == 0 and not queued()
    assert there.send(b, follow, to="/ap/c/jakarta/inbox") == 202
    headers = signatures.sign("POST", "https://elsewhere.example/inbox", f"{follow['actor']}#main-key", there.keys[follow["actor"]], json.dumps(follow).encode())
    assert b.post("/inbox", content=json.dumps(follow), headers=headers).status_code == 401      # what was signed for another server
    for bad in (b"", b"[]", b"{}", b'{"actor": 1}', b"[" * 100_000, b'{"actor": "https://here.example/u/budi", "type": "Follow"}'):
        assert b.post("/inbox", content=bad).status_code == 400
    assert b.post("/inbox", content=b"x" * 1_000_001).status_code == 413
    asked = len(there.asked)
    gone = f"{there.base}/u/unknown"
    assert b.post("/inbox", json={"id": f"{gone}#d", "type": "Delete", "actor": gone, "object": gone}).status_code == 202 and len(there.asked) == asked


def test_a_new_key(there):
    assert there.send(there.b, a_follow(there)) == 202
    me = f"{there.base}/u/tuti"
    there.person("tuti")
    assert there.send(there.b, a_follow(there, "u/budi", number=2)) == 401                       # it was fetched just now
    with SessionLocal() as db:
        db.scalar(select(RemoteActor)).fetched_at = utcnow() - timedelta(hours=1)
        db.commit()
    assert there.send(there.b, a_follow(there, "u/budi", number=2)) == 202 and count(Follower) == 2 and me in there.asked


def test_followers(there):
    b = there.b
    assert there.send(b, a_follow(there)) == there.send(b, a_follow(there)) == 202
    assert count(Follower) == 1 and [a["object"]["id"] for a in queued("Accept")] == [a_follow(there)["id"]] * 2
    assert "1 follower" in b.get("/c/jakarta").text and b.get("/ap/c/jakarta/followers", headers=AP).json()["totalItems"] == 1
    assert there.send(b, a_follow(there, "c/nothing")) == 404
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "sari")).followable = False
        db.commit()
    assert there.send(b, a_follow(there, "u/sari")) == 202 and len(queued("Reject")) == 1 and count(Follower) == 1
    eko = there.person("eko")
    undo = {"id": f"{there.base}/undo", "type": "Undo", "object": a_follow(there)}
    there.send(b, undo | {"actor": eko})
    assert count(Follower) == 1                                      # it isn't theirs
    there.send(b, undo | {"actor": f"{there.base}/u/tuti"})
    assert count(Follower) == 0
    there.send(b, a_follow(there))
    there.send(b, {"id": f"{eko}#d", "type": "Delete", "actor": eko, "object": f"{there.base}/u/tuti"})
    assert count(Follower) == 1
    there.send(b, {"id": f"{there.base}/d", "type": "Delete", "actor": f"{there.base}/u/tuti", "object": f"{there.base}/u/tuti"})
    assert count(Follower) == 0


def a_note(there, who="tuti", number=1, result=None, **more):
    me = f"{there.base}/u/{who}"
    return {"id": f"{there.base}/ap/results/t{number}/u/{who}", "type": "Note", "attributedTo": me, "published": "2026-12-28T10:00:00Z", "url": f"{there.base}/tournament/{number}",
            "mahjongResult": {"kind": "tournament", "name": "Cup", "ruleset": "mcr", "places": [{"rank": 1, "name": "Tuti", "points": 3.5}, {"rank": 2, "name": None, "points": -1}],
                              "own": {"rank": 1, "of": 2}, **(result or {})}, **more}


def follow_tuti(there):
    from mahjongnet import accounts, following
    with SessionLocal() as db:
        budi = accounts.find(db, "budi")
        following.follow(db, budi, following.look_up(db, f"{there.base}/u/tuti"))
        code = db.scalar(select(Follow)).code
    return f"https://here.example/ap/follows/{code}"


def test_results_from_elsewhere(there):
    b, tuti = there.b, f"{there.base}/u/tuti"
    def create(note, **more):
        return {"id": f"{note['id']}#c", "type": "Create", "actor": tuti, "object": note, **more}
    there.send(b, create(a_note(there)))
    assert count(RemoteResult) == 0                                  # nobody follows them
    mine = follow_tuti(there)
    there.send(b, create(a_note(there)))
    assert count(RemoteResult) == 0                                  # not accepted yet
    there.send(b, {"id": f"{tuti}/a", "type": "Accept", "actor": there.person("eko"), "object": mine})
    with SessionLocal() as db:
        assert db.scalar(select(Follow.state)) == "sent"
    there.send(b, {"id": f"{tuti}/a", "type": "Accept", "actor": tuti, "object": mine})
    there.send(b, create(a_note(there)))
    assert count(RemoteResult) == 1
    for wrong in (a_note(there, "eko", 2), a_note(there, number=3, attributedTo=f"{there.base}/u/eko"), a_note(there, number=4) | {"id": "https://third.example/x"}, a_note(there, number=5, published="soon"),
                  a_note(there, number=6, published="2099-01-01T00:00:00Z"), a_note(there, number=7, result={"places": []}), a_note(there, number=8, result={"places": "x"}),
                  a_note(there, number=9, result={"kind": "x"}), a_note(there, number=10, result={"places": [{"rank": 1, "points": 1e30}, 5, {"rank": True, "points": 1}]}),
                  a_note(there, number=11) | {"mahjongResult": "x"}):
        there.send(b, create(wrong))
        assert count(RemoteResult) == 1, wrong
    there.send(b, create(a_note(there, number=12, url="javascript:alert(1)", result={"name": "<i>Cup</i>", "ruleset": "new-rules", "hands": -5, "places": [{"rank": 1, "name": "<script>", "points": 5}] * 300})))
    with SessionLocal() as db:
        kept = db.scalar(select(RemoteResult).order_by(RemoteResult.id.desc()))
        assert kept.url == kept.ap_id and len(kept.data["places"]) == 100
    b.submit("/login", username="budi", password=PASSWORD)
    page = b.get("/following").text
    assert "<script>\n" not in page and "&lt;script&gt;" in page and "new-rules" in page and "Place 1 of 2" in page and "javascript:" not in page and "other.example" in page
    there.send(b, {"id": f"{tuti}/u", "type": "Update", "actor": tuti, "object": a_note(there, result={"name": "Corrected"})})
    assert "Corrected" in b.get("/following").text and count(RemoteResult) == 2
    there.send(b, {"id": f"{tuti}/d", "type": "Delete", "actor": tuti, "object": {"type": "Tombstone", "id": a_note(there)["id"]}})
    assert count(RemoteResult) == 1
    there.send(b, {"id": f"{tuti}/p", "type": "Update", "actor": tuti, "object": there.things[tuti] | {"name": "Tuti Baru"}})
    assert "Tuti Baru" in b.get("/following").text
    there.send(b, {"id": f"{tuti}/p", "type": "Update", "actor": tuti, "object": there.things[f"{there.base}/u/eko"] | {"name": "Not mine"}})
    with SessionLocal() as db:
        assert db.scalar(select(RemoteActor.title).where(RemoteActor.name == "eko")) == "<b>eko</b>"
    number = re.search(r'/remote/(\d+)', b.get("/following").text)[1]
    b.submit(f"/remote/{number}/follow", on="")
    assert count(Follow) == count(RemoteResult) == 0 and queued("Undo")[0]["object"]["id"] == mine


def test_looking_up(there):
    b, tuti = there.b, f"{there.base}/u/tuti"
    b.submit("/login", username="budi", password=PASSWORD)
    there.things[f"{there.base}/.well-known/webfinger?resource=acct%3Atuti%40other.example"] = {"links": [{"rel": "self", "type": "application/activity+json", "href": tuti}]}
    there.things[f"{tuti}/outbox"]["orderedItems"] = [{"type": "Create", "object": a_note(there)}, 5]
    path = b.submit("/following", address="@tuti@other.example").headers["location"]
    page = b.get(path).text
    assert "&lt;b&gt;tuti&lt;/b&gt;" in page and "Cup" in page and ">Follow<" in page
    for wrong in ("@nobody@other.example", "https://other.example/nothing", "https://localhost/x", "x@y@z", "ftp://other.example/"):
        assert b.submit("/following", address=wrong).status_code in (400, 404), wrong
    there.things[f"{there.base}/liar"] = {**there.things[tuti], "id": "https://third.example/u/x"}
    assert b.submit("/following", address=f"{there.base}/liar").status_code == 400
    there.person("masto", mahjongnet=None)
    path = b.submit("/following", address=f"{there.base}/u/masto").headers["location"]
    assert b.submit(f"{path}/follow", on="1").status_code == 400 and count(Follow) == 0
    assert browser_without(b).get(path).status_code == 303


def browser_without(b):
    from mahjongnet.app import app
    return type(b)(app, follow_redirects=False)


def test_blocking(there):
    b = there.b
    there.send(b, a_follow(there))
    follow_tuti(there)
    b.submit("/login", username="budi", password=PASSWORD)
    assert b.submit("/admin/servers", domain="other.example", on="1").status_code == 403         # without the powers
    b.submit("/admin", password=PASSWORD, next="/")
    page = b.get("/admin/servers").text
    assert "other.example" in page and "Followers there: 1" in page and "Followed from here: 1" in page
    assert b.submit("/admin/servers", domain="x", on="1").status_code == 400 and b.submit("/admin/servers", domain="here.example", on="1").status_code == 400
    b.submit("/admin/servers", domain="https://Other.example/", why="Fakes", on="1")
    assert count(Follower) == count(Follow) == count(RemoteActor) == count(Delivery) == 0
    page = b.get("/admin/servers").text
    assert "Fakes" in page and "blocked the server other.example" in b.get("/admin/log").text
    assert there.send(b, a_follow(there)) == 403 and b.submit("/following", address=f"{there.base}/u/tuti").status_code == 400
    b.submit("/admin/servers", domain="other.example", on="")
    assert there.send(b, a_follow(there)) == 202


def test_turned_off(there, monkeypatch):
    monkeypatch.setattr(settings, "federation", False)
    assert there.send(there.b, a_follow(there)) == 403 and count(RemoteActor) == 0
    there.b.submit("/login", username="budi", password=PASSWORD)
    assert there.b.submit("/following", address="@tuti@other.example").status_code == 403


def test_sharing(there):
    b = there.b
    b.submit("/login", username="budi", password=PASSWORD)
    def share(everything=True):
        with SessionLocal() as db:
            before = db.scalar(select(func.max(Delivery.id))) or 0
            outbound.share(db, timedelta(0), everything)
            return [json.loads(d.payload) for d in db.scalars(select(Delivery).where(Delivery.id > before).order_by(Delivery.id))]
    finished(b, club="jakarta")
    there.send(b, a_follow(there))
    there.send(b, a_follow(there, "u/sari", number=2))
    assert share() == []                                             # it was over before they followed
    path = finished(b, club="jakarta")
    sent = share()
    assert sorted(a["actor"].rsplit("/", 1)[1] for a in sent) == ["jakarta", "sari"] and {a["type"] for a in sent} == {"Create"}
    note = next(a["object"] for a in sent if a["actor"].endswith("sari"))
    assert note["url"] == f"https://here.example{path}" and "Casual play" in note["content"] and note["contentMap"]["id"] != note["content"]
    assert note["mahjongResult"]["own"]["of"] == 4 and [p["name"] for p in note["mahjongResult"]["places"]][0] == "Budi" and "Somebody" not in note["content"]
    assert b.get(note["id"].removeprefix("https://here.example"), headers=AP).json()["mahjongResult"] == note["mahjongResult"]
    assert len(b.get("/ap/u/sari/outbox", headers=AP).json()["orderedItems"]) == 2
    assert share() == []
    b.submit(f"{path}/end", ended="")
    assert share() == []                                             # opened again: nothing until it's over
    with SessionLocal() as db:
        game = db.scalar(select(CasualGame).where(CasualGame.code == path[6:]))
        seats, hand = [p.id for p in game.seated], game.hands[0]
    assert send(b, path, 2, who=seats, **WIN).status_code == 200 and hand
    b.submit(f"{path}/end", ended="1")
    assert {a["type"] for a in share(False)} == {"Update"}
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "budi")).followable = False
        db.commit()
    assert share(False) == []
    changed = share()
    assert {a["type"] for a in changed} == {"Update"} and "Budi" not in json.dumps(changed) and "Somebody" in json.dumps(changed)
    s = browser_without(b)
    s.base_url = b.base_url
    s.submit("/login", username="sari", password=PASSWORD)
    s.submit("/settings/profile", display_name="Sari Dewi")
    kinds = [(a["type"], a["object"]["type"]) for a in share()]
    assert ("Update", "Person") in kinds and ("Update", "Note") in kinds
    s.submit("/settings/following", followable="")
    assert [a["type"] for a in queued("Delete", "Reject")] == ["Delete", "Reject"] and b.get("/ap/u/sari/outbox", headers=AP).json()["orderedItems"] == []
    share()
    b.submit(f"{path}/delete", sure="1")
    [gone] = share()
    assert gone["type"] == "Delete" and gone["object"]["id"].endswith("/c/jakarta")
    b.submit("/c/jakarta/delete", sure="1")
    assert queued("Delete")[-1]["object"] == "https://here.example/c/jakarta" and count(Follower) == 0
    with SessionLocal() as db:
        assert db.scalar(select(Delivery.key).order_by(Delivery.id.desc())) and count(Shared) == 0


def test_sending(there, monkeypatch):
    sent, answers = [], [503, 200, 200]
    def request(method, url, headers, body=None):
        sent.append(json.loads(body)["type"])
        return net.Answer(answers.pop(0), b"", url)
    monkeypatch.setattr(net, "request", request)
    there.send(there.b, a_follow(there))
    there.send(there.b, a_follow(there, "u/budi", number=2))
    worker.deliver()
    assert len(sent) == 1 and count(Delivery) == 2 and worker.deliver() == 0                     # the second one waits for the first
    with SessionLocal() as db:
        for d in db.scalars(select(Delivery)):
            d.next_at = utcnow()
        db.commit()
    worker.deliver()
    assert len(sent) == 3 and count(Delivery) == 0
    answers.append(410)
    follow_tuti(there)
    worker.deliver()
    with SessionLocal() as db:
        assert db.scalar(select(Follow.state)) == "refused" and db.scalar(select(Delivery.failed))
    worker.tidy()


def test_private_addresses(monkeypatch):
    for url in ("http://example.com/", "https://127.0.0.1/", "https://[::1]/", "https://10.0.0.1/", "https://localhost/", "https://169.254.169.254/latest", "https://[::ffff:127.0.0.1]/", "file:///etc/passwd",
                "https://user@example.com/", "https://example.com\r\nX: y/", ""):
        with pytest.raises(net.NetError):
            net.request("GET", url, {})
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 443)), (0, 0, 0, "", ("192.168.1.1", 443))])
    with pytest.raises(net.NetError, match="private"):
        net.request("GET", "https://sneaky.example/", {})
    assert net.host_of("https://A.example:443/x") == "a.example" and net.host_of("https://a.example:8443") == "a.example:8443"


# ---- two servers

class Server:
    def __init__(self, folder, name):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.domain, self.base = f"127.0.0.1:{port}", f"http://127.0.0.1:{port}"
        env = os.environ | {"MAHJONGNET_DB": str(folder / f"{name}.db"), "MAHJONGNET_BASE_URL": self.base, "MAHJONGNET_PORT": str(port), "MAHJONGNET_ALLOW_PRIVATE": "true"}
        self.log = open(folder / f"{name}.log", "wb")
        self.process = subprocess.Popen([sys.executable, "-m", "mahjongnet", "serve"], env=env, cwd=Path(__file__).parent.parent, stdout=self.log, stderr=self.log)
        soon(lambda: self.up())

    def up(self):
        try:
            return httpx.get(f"{self.base}/api/v1").status_code == 200
        except httpx.HTTPError:
            return False

    def person(self, name):
        return Person(self, name)

    def stop(self):
        self.process.terminate()
        self.process.wait(10)
        self.log.close()


class Person(httpx.Client):
    def __init__(self, server, name):
        super().__init__(base_url=server.base, timeout=30)
        assert self.submit("/register", username=name, password=PASSWORD).status_code == 303

    def submit(self, path, **data):
        return self.post(path, data={"csrf": re.search(r'name="csrf" value="([^"]+)"', self.get("/").text)[1], **data})


def soon(check, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := check():
            return found
        time.sleep(0.2)
    raise AssertionError(f"it didn't happen in {seconds} seconds")


def test_two_servers(tmp_path):
    one, two = Server(tmp_path, "one"), Server(tmp_path, "two")
    try:
        budi, sari = one.person("budi"), two.person("sari")
        budi.submit("/new-club", title="Klub Jakarta", name="jakarta")
        key = re.search(r'data-copy="(mjn_[^"]+)"', budi.submit("/settings/keys", name="Test", access="write").text)[1]
        def played():
            ask = lambda path, data=None: httpx.post(f"{one.base}/api/v1{path}", json=data, headers={"Authorization": f"Bearer {key}"}).raise_for_status().json()  # noqa: E731
            game = ask("/games", {"players": ["@budi", "Ani", "Joko", "Dewi"], "ruleset": "zung-jung", "club": "jakarta"})
            ask(f"/games/{game['code']}/hands", {"id": "first-hand", "seats": [p["id"] for p in game["players"]], **WIN})
            ask(f"/games/{game['code']}/end")
            return f"/play/{game['code']}"
        before = played()
        page = sari.submit("/following", address=f"!jakarta@{one.domain}").headers["location"]
        assert before in sari.get(page).text and before not in sari.get("/following").text
        sari.submit(f"{page}/follow", on="1")
        soon(lambda: before in sari.get("/following").text)          # followed, accepted, and what was there before
        assert "1 follower" in budi.get("/c/jakarta").text
        after = played()
        soon(lambda: after in sari.get("/following").text)
        budi.submit("/c/jakarta/settings", title="Klub Baru", description="")
        soon(lambda: "Klub Baru" in sari.get(page).text)
        budi.submit(f"{after}/delete", sure="1")
        soon(lambda: after not in sari.get("/following").text)
        sari.submit(f"{page}/follow", on="")
        soon(lambda: "1 follower" not in budi.get("/c/jakarta").text)
    finally:
        one.stop()
        two.stop()
    for name in ("one", "two"):
        assert "Traceback" not in (tmp_path / f"{name}.log").read_text(errors="replace")
