"""Notifications: the encryption, who gets which, and when."""

import json
from datetime import date, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func, select

from conftest import PASSWORD
from mahjongnet import push
from mahjongnet.db import SessionLocal
from mahjongnet.models import Device
from test_club_life import a_night
from test_web import a_club, a_tournament

SCRIPT = {"X-MahjongNet": "1"}


class Phone:
    """A browser that has turned them on, and can read what it gets."""

    def __init__(self, b, name, offset=0):
        self.b, self.address, self.key, self.auth = b, f"https://push.example/{name}", ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef"
        r = b.post("/settings/notifications/on", headers=SCRIPT, json={"address": self.address, "key": push._b64(push._point(self.key.public_key())), "auth": push._b64(self.auth), "offset": offset})
        assert r.status_code == 200, r.text

    def read(self, body):
        salt, mine, sealed = body[:16], body[21:86], body[86:]
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), mine))
        secret = push._derive(shared, self.auth, b"WebPush: info\0" + push._point(self.key.public_key()) + mine, 32)
        text = AESGCM(push._derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)).decrypt(push._derive(secret, salt, b"Content-Encoding: nonce\0", 12), sealed, None)
        assert text[-1:] == b"\2"
        return json.loads(text[:-1])


@pytest.fixture
def sent(monkeypatch):
    """What was sent where. Answers with `sent.status`."""
    class Sent(list):
        status = 201

        def to(self, phone):
            found = [phone.read(body) for address, _, body in self if address == phone.address]
            self.clear()
            return found
    found = Sent()

    class Now:
        def submit(self, work, *args):
            work(*args)
    monkeypatch.setattr(push, "_pool", Now())
    monkeypatch.setattr(push, "_post", lambda address, headers, body: found.append((address, headers, body)) or found.status)
    return found


def devices():
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(Device))


def test_the_example_of_the_standard():
    """RFC 8291, section 5."""
    own = ec.derive_private_key(int.from_bytes(push._unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    key = push._unb64("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4")
    assert push._b64(push.encrypt(b"When I grow up, I want to be a watermelon", key, push._unb64("BTBZMqHH6r4Tts7J_aSIgg"), own, push._unb64("DGv6ra1nlYgDCS1FRnbzlw"))) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_messages(browser, sent):
    budi, sari = browser("budi"), browser("sari")
    phone = Phone(sari, "sari")
    budi.submit("/messages/sari", text="Main nanti malam?")
    address, headers, _ = sent[0]
    assert sent.to(phone) == [{"title": "budi", "text": "Main nanti malam?", "path": "/messages/budi", "tag": "/messages/budi"}]
    scheme, rest = headers["Authorization"].split(" ", 1)
    parts = dict(p.strip().split("=", 1) for p in rest.split(","))
    head, about, signature = parts["t"].split(".")
    r, s = (int.from_bytes(push._unb64(signature)[i:i + 32], "big") for i in (0, 32))
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push._unb64(parts["k"])).verify(encode_dss_signature(r, s), f"{head}.{about}".encode(), ec.ECDSA(hashes.SHA256()))
    assert scheme == "vapid" and json.loads(push._unb64(about))["aud"] == "https://push.example" and parts["k"] in sari.get("/settings/notifications").text
    sari.submit("/messages/budi", text="Ya!")
    assert sent == []                                                # budi hasn't turned them on, and sari wrote it
    budi.submit("/messages/sari", text="x" * 3000)
    assert len(sent.to(phone)[0]["text"]) == push.LONGEST


def test_choosing(browser, sent):
    budi, sari = browser("budi"), browser("sari")
    phone = Phone(sari, "sari")
    sari.submit("/settings/notifications", kind=["table", "event"])
    budi.submit("/messages/sari", text="Halo")
    assert sent == []
    sari.submit("/settings/notifications", kind=["message"])
    budi.submit("/messages/sari", text="Halo lagi")
    assert len(sent.to(phone)) == 1
    assert sari.post("/settings/notifications/test", headers=SCRIPT).json() == {"devices": 1} and len(sent.to(phone)) == 1


def test_turning_them_off(browser, sent):
    b = browser("budi")
    assert b.post("/settings/notifications/on", json={}).status_code == 403                                  # not from the script
    for wrong in ({}, {"address": "http://push.example/x"}, {"address": "https://push.example/x", "key": "AAAA", "auth": "AAAA"}):
        assert b.post("/settings/notifications/on", headers=SCRIPT, json=wrong).status_code == 400
    Phone(b, "one")
    Phone(b, "two")                                                  # the same browser has another address now
    assert devices() == 1 and 'data-known="1"' in b.get("/settings/notifications").text
    b.post("/settings/notifications/off", headers=SCRIPT)
    assert devices() == 0 and 'data-known=""' in b.get("/settings/notifications").text
    Phone(b, "one")
    b.submit("/logout")
    assert devices() == 0


def test_a_new_password(browser, sent):
    from conftest import PASSWORD
    budi, sari = browser("budi"), browser("sari")
    here = Phone(budi, "here")
    elsewhere = browser()
    elsewhere.submit("/login", username="budi", password=PASSWORD)
    there = Phone(elsewhere, "there")
    budi.submit("/settings/password", old=PASSWORD, new="green dragon 14")
    sari.submit("/messages/budi", text="Halo")
    assert [address for address, _, _ in sent] == [here.address]
    assert there.address != here.address and len(sent.to(here)) == 1


def test_somebody_else_logs_in(browser, sent):
    from conftest import PASSWORD
    budi, sari = browser("budi"), browser("sari")
    Phone(budi, "budi")
    budi.submit("/login", username="sari", password=PASSWORD)
    sari.submit("/messages/budi", text="Halo")
    assert sent == [] and devices() == 0


def test_one_that_is_gone(browser, sent):
    budi, sari = browser("budi"), browser("sari")
    Phone(sari, "sari")
    sent.status = 500
    budi.submit("/messages/sari", text="Satu")
    assert devices() == 1
    sent.status = 410
    budi.submit("/messages/sari", text="Dua")
    assert devices() == 0


def test_a_round(browser, sent):
    browser("admin1")
    budi, sari = browser("budi"), browser("sari")
    a_club(budi)
    t = a_tournament(budi, 7, signup="accounts")
    sari.submit(f"{t}/sign-up", name="Sari")
    assert "Get a notification when your table is ready" in sari.get(t).text
    phone = Phone(sari, "sari")
    assert "Get a notification when your table is ready" not in sari.get(t).text
    sari.submit("/language", code="id")
    budi.submit(f"{t}/round/1/draw", seating="random")
    assert sent == []                                                # nobody else sees them yet
    budi.submit(f"{t}/round/1/start")
    (got,) = sent.to(phone)
    assert got["title"].startswith("Anda bermain di meja") and got["path"].startswith(f"{t}/round/1/table/") and "Sari" in sari.get(got["path"]).text


def test_the_waiting_list(browser, sent):
    browser("admin1")
    budi, sari, wei = browser("budi"), browser("sari"), browser("wei")
    a_club(budi)
    t = a_tournament(budi, 7, signup="accounts", places="8")
    wei.submit(f"{t}/sign-up", name="Wei")
    phone = Phone(sari, "sari")
    sari.submit(f"{t}/sign-up", name="Sari")
    assert sent == []
    wei.submit(f"{t}/cancel")
    assert sent.to(phone)[0]["text"] == "You were on the waiting list, and now you have a place."


def test_events(browser, sent):
    browser("admin1")
    budi, sari = browser("budi"), browser("sari")
    a_club(budi)
    night = a_night(budi)
    phone, own = Phone(sari, "sari"), Phone(budi, "budi")
    for b in (budi, sari):
        b.submit(f"{night}/coming", come="yes")
    budi.submit(f"{night}/cancel", off="yes")
    assert not any(address == own.address for address, _, _ in sent) and "This is cancelled." in sent.to(phone)[0]["text"]
    budi.submit(f"{night}/cancel", off="yes")
    assert sent == []
    budi.submit(f"{night}/cancel", off="no")
    assert "It's on after all" in sent.to(phone)[0]["text"]
    budi.submit(f"{night}/delete")
    got = sent.to(phone)[0]
    assert "This is cancelled." in got["text"] and sari.get(got["path"]).status_code == 200


def test_reminders(browser, sent, monkeypatch):
    browser("admin1")
    budi, sari = browser("budi"), browser("sari")
    a_club(budi)
    phone = Phone(sari, "sari", offset=480)
    on = date.today() + timedelta(days=1)
    night = a_night(budi, date=on.isoformat(), time="19:00", until="")
    sari.submit(f"{night}/coming", come="yes")
    def at(hour, minute=0):                                          # in UTC
        monkeypatch.setattr(push, "utcnow", lambda: datetime(on.year, on.month, on.day, hour, minute))
        with SessionLocal() as db:
            push.remind(db)
        return sent.to(phone)
    assert at(7, 59) == []                                           # 15:59 where sari is
    (got,) = at(8)
    assert "19:00" in got["text"] and got["path"] == night
    assert at(8, 1) == at(12) == []


def test_comments_and_clubs(browser, sent):
    browser("admin1")
    budi, sari, wei = browser("budi"), browser("sari"), browser("wei")
    a_club(budi)
    boss, phone = Phone(budi, "budi"), Phone(sari, "sari")
    t = a_tournament(budi)
    talk = f"/talk/tournament/{t.rsplit('/', 1)[-1]}"
    sari.submit(talk, text="Seru!")
    assert sent.to(boss)[0]["path"] == f"{t}#talk"
    wei.submit(talk, text="Ya")
    assert {address for address, _, _ in sent} == {boss.address, phone.address}
    sent.clear()
    budi.submit("/c/jakarta/joining", adding="organizers", joining="apply", approving="organizers")
    sent.clear()
    sari.submit("/c/jakarta/join", text="Halo")
    assert "sari would like to join." == sent.to(boss)[0]["text"]
    budi.submit("/c/jakarta/applications", username="sari", yes="1")
    assert sent.to(phone)[0]["text"] == "You're a member of the club now."


def test_the_offer_after_logging_in(browser):
    """In a browser that somebody hasn't used before, until they answer."""
    b = browser("budi")
    for path in ("/", "/calendar"):
        assert "data-offer" in b.get(path).text and "notify.js" in b.get(path).text
    assert all("data-offer" not in b.get(path).text for path in ("/install", "/settings/notifications", "/nothing"))
    assert b.post("/settings/device/answered", json={}).status_code == 403 and "data-offer" in b.get("/").text                       # not from another site
    assert b.post("/settings/device/answered", json={}, headers=SCRIPT).status_code == 200 and "data-offer" not in b.get("/").text
    b.submit("/logout")
    assert "data-offer" not in b.get("/").text
    b.submit("/login", username="budi", password=PASSWORD)
    assert "data-offer" not in b.get("/").text                       # they answered here before
    b.submit("/logout")
    b.submit("/register", username="sari", password=PASSWORD)
    assert "data-offer" in b.get("/").text                           # somebody else
    other = browser()
    assert "data-offer" not in other.get("/").text
    other.submit("/login", username="budi", password=PASSWORD)
    assert "data-offer" in other.get("/").text                       # another device
