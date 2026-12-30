"""Venues, and the cities of people and clubs."""

import json
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

import mahjongnet
from mahjongnet import positions, venues
from mahjongnet.db import SessionLocal
from mahjongnet.models import AdminNote, CasualGame, Club, GameNight, Tournament, User, Venue

from test_casual import send
from test_club_life import a_night
from test_play import WIN
from test_web import a_club, a_tournament

CAFE = {"name": "Kopi Naga", "country": "Indonesia", "province": "Kalimantan Timur", "city": "Tanjung Redeb", "address": "Jl. Pemuda 1", "hours": "Sen–Jum 10:00–22:00\nSab 10:00–24:00", "fee": "Rp50.000",
        "about": "Empat meja", "link": "instagram.com/kopinaga"}
SEATS = {f"seat{n}": name for n, name in enumerate(("@budi", "Ani", "Joko", "Dewi"))}


@pytest.fixture
def boss(browser):
    browser("admin1")
    b = browser("budi")
    a_club(b)
    return b


def add(b, **values):
    return b.submit("/venues/new", **CAFE | values).headers["location"]


def number(path):
    return path.rsplit("/", 1)[1]


def test_page(boss, browser):
    path = add(boss, club="jakarta")
    for b in (browser(), browser("sari")):
        page = b.get(path).text
        assert all(text in page for text in ("Kopi Naga", "Tanjung Redeb, Kalimantan Timur, Indonesia", "Jl. Pemuda 1", "Sab 10:00–24:00", "Fee: Rp50.000 per table, per hour", "https://instagram.com/kopinaga", "google.com/maps/search", "/c/jakarta"))
        assert f"{path}/edit" not in page and path in b.get("/venues").text and path in b.get("/c/jakarta").text
    assert browser().submit("/venues/new", **CAFE).status_code == 303 and browser().get("/venues/new").status_code == 303
    assert path in browser().get("/venues?q=naga+redeb").text and "Nothing was found" in browser().get("/venues?q=zzz").text
    assert browser().get("/venues/99").status_code == browser().get("/venues/99999999999999999999").status_code == 404


def test_mistakes(boss):
    add(boss)
    for wrong in ({"name": " "}, {"country": ""}, {"city": ""}, {"link": "javascript:x"}, {"club": "lain"}, {"name": "KOPI NAGA", "city": "tanjung redeb"}):
        answer = boss.submit("/venues/new", **CAFE | {"name": "Lain"} | wrong)
        assert answer.status_code == 400 and "Empat meja" in answer.text
    path = add(boss, name="Lain", country="INDONESIA", city="tanjung redeb")
    assert "Tanjung Redeb, Kalimantan Timur, Indonesia" in boss.get(path).text       # spelled like the others


def test_no_more_than_ten_a_day(boss):
    for n in range(venues.A_DAY):
        add(boss, name=f"V{n}")
    assert boss.submit("/venues/new", **CAFE).status_code == 429


def test_owner(boss, browser):
    path, sari, tono = add(boss), browser("sari"), browser("tono")
    assert sari.submit(f"{path}/edit", **CAFE).status_code == sari.submit(f"{path}/owner", username="sari").status_code == sari.submit(f"{path}/delete", sure="1").status_code == 403
    assert boss.submit(f"{path}/owner", username="nobody").status_code == 400
    boss.submit(f"{path}/owner", username="@sari")
    assert sari.submit(f"{path}/edit", **CAFE | {"fee": "Rp15.000", "fee_per": "person"}).status_code == 303 and "Fee: Rp15.000 per person, per hour" in tono.get(path).text
    assert boss.submit(f"{path}/edit", **CAFE).status_code == 403 and f"{path}/edit" not in boss.get(path).text
    assert sari.submit(f"{path}/edit", **CAFE | {"club": "jakarta"}).status_code == 400                     # she doesn't run it


def test_organizers_of_its_club(boss, browser):
    sari = browser("sari")
    path = add(boss, club="jakarta")
    boss.submit(f"{path}/owner", username="sari")
    assert boss.submit(f"{path}/edit", **CAFE | {"club": "jakarta", "about": "Baru"}).status_code == 303
    assert boss.submit(f"{path}/owner", username="budi").status_code == 403
    assert sari.submit(f"{path}/edit", **CAFE | {"club": "jakarta"}).status_code == 303                       # it keeps the club that it has


def test_admin(boss, browser):
    path = add(boss)
    sari = browser("sari")
    with SessionLocal() as db:
        venue, boss_ = db.scalar(select(Venue)), db.scalar(select(User).where(User.username == "admin1"))
        assert not venues.may_change(venue, boss_)
        boss_.powers = 100
        venues.assign(db, boss_, venue, "sari")
        assert db.scalar(select(AdminNote.what)) == "venue-owner"
    assert f"{path}/edit" in sari.get(path).text


def order(b, address):
    page = b.get(address).text
    return sorted(("Kopi Naga", "Dekat", "Provinsi", "Negeri", "Asing"), key=page.index)


def test_the_closest_first(boss, browser):
    sari = browser("sari")
    add(boss, name="Asing", country="Australia", province="", city="Perth")
    add(boss, name="Negeri", province="Bali", city="Denpasar")
    add(boss, name="Provinsi", city="Samarinda")
    add(boss, name="Dekat")
    add(boss, club="jakarta", city="Berau")
    sari.submit("/settings/city", country="indonesia", province="kalimantan timur", city="TANJUNG REDEB")
    for address in ("/venues", "/play/new"):
        assert order(sari, address)[0] == "Dekat" and order(sari, address)[-2:] == ["Negeri", "Asing"]
    assert "Tanjung Redeb" in sari.get("/settings").text and "Tanjung Redeb" not in boss.get("/u/sari").text
    boss.submit("/settings/city", country="Australia", city="Perth")
    assert order(boss, "/play/new")[:2] == ["Kopi Naga", "Asing"]
    boss.submit("/c/jakarta/city", country="Indonesia", province="Bali", city="Denpasar")
    assert order(boss, "/c/jakarta/new")[:2] == order(boss, "/c/jakarta/events/new")[:2] == ["Kopi Naga", "Negeri"]    # its city counts before that of whoever plans
    assert "Denpasar, Indonesia" in browser().get("/c/jakarta").text
    assert sari.submit("/c/jakarta/city", country="x").status_code == 403 and sari.submit("/settings/city", city="x").status_code == 400
    sari.submit("/settings/city")
    with SessionLocal() as db:
        assert db.scalar(select(User.city).where(User.username == "sari")) == ""


def test_casual_game(boss, browser):
    path = add(boss)
    assert f'value="{number(path)}" selected' in boss.get(f"/play/new?venue={number(path)}").text
    assert boss.submit("/play/new", **SEATS, club="-", venue="99").status_code == 400
    game = boss.submit("/play/new", **SEATS, club="-", venue=number(path)).headers["location"]
    assert path in browser().get(game).text and game not in browser().get(path).text
    send(boss, game, **WIN)
    boss.submit(f"{game}/end", ended="1")
    assert game in browser().get(path).text
    boss.submit(f"{game}/venue", venue="")
    assert path not in browser().get(game).text
    assert browser("sari").submit(f"{game}/venue", venue=number(path)).status_code == 403
    boss.submit(f"{game}/venue", venue=number(path))
    assert boss.submit(f"{path}/delete").status_code == 400
    boss.submit(f"{path}/delete", sure="1")
    assert browser().get(game).status_code == 200 and browser().get(path).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(CasualGame)).venue_id is None


def test_events(boss, browser):
    path = add(boss)
    night = a_night(boss, venue=number(path), place="", every="week")
    t = a_tournament(boss, venue=number(path), place="", date=(date.today() + timedelta(days=3)).isoformat())
    guest = browser()
    for event in (night, t):
        page = guest.get(event).text
        assert path in page and "Kopi Naga, Tanjung Redeb" in page and event in guest.get(path).text
    assert "LOCATION:Kopi Naga\\, Jl. Pemuda 1" in guest.get(f"{t}/calendar.ics").text.replace("\r\n ", "")
    assert "Kopi Naga" in boss.get(f"{t}/settings").text and f'data-chosen="{number(path)}"' in boss.get(f"{t}/settings").text
    boss.submit(f"{path}/edit", **CAFE | {"name": "Kopi Baru"})
    assert "Kopi Baru, Tanjung Redeb" in guest.get(night).text and "Kopi Baru, Tanjung Redeb" in guest.get(t).text
    boss.submit(f"{path}/delete", sure="1")
    with SessionLocal() as db:
        nights = db.scalars(select(GameNight)).all()
        assert len(nights) > 3 and {(n.place, n.venue_id) for n in nights} == {("Kopi Baru, Tanjung Redeb", None)}
        assert nights[0].series.details["venue_id"] is None and db.scalar(select(Tournament)).place == "Kopi Baru, Tanjung Redeb"
    assert "Kopi Baru" in guest.get(night).text and boss.get(f"{night}/edit").status_code == 200


def test_back_to_the_form(boss):
    path = boss.submit("/venues/new", **CAFE, back="/play/new?club=jakarta").headers["location"]
    assert path.startswith("/play/new?club=jakarta&venue=") and " selected>Kopi Naga" in boss.get(path).text
    away = boss.submit("/venues/new", **CAFE | {"name": "B"}, back="https://evil.example/").headers["location"]
    assert away.startswith("/?venue=")


def test_club_goes(boss):
    path = add(boss, club="jakarta")
    from mahjongnet import clubs
    with SessionLocal() as db:
        clubs.delete(db, db.scalar(select(Club)))
    assert boss.get(path).status_code == 200


def test_api(boss, browser):
    path = add(boss)
    boss.submit("/play/new", **SEATS, club="-", venue=number(path))
    found = browser().get("/api/v1/venues").json()["venues"]
    assert [v["name"] for v in found] == ["Kopi Naga"]
    one = browser().get(f"/api/v1/venues/{number(path)}").json()
    assert one["fee_per_hour"] == "Rp50.000" and one["fee_per"] == "table" and one["owner"]["username"] == "budi"
    assert browser().get("/api/v1/venues/99").status_code == 404


@pytest.mark.parametrize("text, found", [("-2.15470, 117.49530", (-2.1547, 117.4953)), ("https://www.google.com/maps/place/X/@-2.1547,117.4953,17z/data=x", (-2.1547, 117.4953)),
                                         ("https://www.openstreetmap.org/#map=17/-2.15470/117.49530", (-2.1547, 117.4953)), *((text, (-2.1547, 117.4953)) for text in ("-2,15470, 117,49530", "-2,1547 117,4953", "-2,1547; 117,4953", "-2,1547,117,4953", "\u22122.1547 117.4953")),
                                         ("", (None, None))])
def test_position(boss, text, found):
    path = add(boss, at=text)
    with SessionLocal() as db:
        venue = db.scalar(select(Venue))
        assert (venue.lat, venue.lon) == found
    page = boss.get(path)
    assert ("data-pins" in page.text) == ("maps/dir" in page.text) == bool(text)
    assert ("data-pins" in boss.get("/venues").text) == bool(text)


def test_map(boss, browser):
    path = add(boss, at="-2.1547, 117.4953", name='<b>"X"</b>')
    page = browser().get("/venues")
    assert "img-src 'self' https://tile.openstreetmap.org data:;" in page.headers["content-security-policy"] and "openstreetmap.org/copyright" in page.text and "<b>" not in page.text
    assert "openstreetmap" not in browser().get("/").headers["content-security-policy"]
    assert browser().get(f"/api/v1/venues/{number(path)}").json()["latitude"] == -2.1547
    assert 'value="-2.15470, 117.49530"' in boss.get(f"{path}/edit").text
    boss.submit("/settings/city", country="Indonesia", province="Kalimantan Timur", city="Samarinda")
    assert 'data-start="[-2.1547, 117.4953, 8]"' in boss.get("/venues/new").text           # in the same province
    for wrong in ("over there", "91.5, 10.5", "https://maps.app.goo.gl/abc", "-2,15470", "95,5; 10,5"):
        assert boss.submit("/venues/new", **CAFE, at=wrong).status_code == 400


def test_no_maps(boss, monkeypatch):
    from mahjongnet.config import settings
    monkeypatch.setattr(settings, "map_tiles", "")
    path = add(boss, at="-2.1547, 117.4953")
    for page in (boss.get(path), boss.get("/venues"), boss.get(f"{path}/edit")):
        assert "data-pins" not in page.text and "openstreetmap" not in page.headers["content-security-policy"]


def test_places_are_suggested_again(boss, browser):
    sari = browser("sari")
    sari.submit("/settings/city", country="Indonesia", province="Bali", city="denpasar")
    for address in ("/settings", "/venues/new", "/c/jakarta/settings"):
        assert '<option value="denpasar">' in boss.get(address).text and '<option value="Bali">' in boss.get(address).text
    sari.submit("/settings/city", country="Indonesia", province="Bali", city="Denpasar")                # she's the only one who has it, so she can correct it
    page = boss.get("/venues/new").text
    assert '<option value="Denpasar">' in page and "denpasar" not in page
    path = add(boss, city="DENPASAR", province="bali")
    assert "Denpasar, Bali, Indonesia" in boss.get(path).text
    with SessionLocal() as db:
        assert venues.towns(db) == [["Indonesia", "Bali", "Denpasar"]]


SINGAPORE, ZURICH = (1.2868, 103.8545), (47.4, 8.6)
PASTED = [("6PH57VP3+PR", None, SINGAPORE), ("see 6ph57vp3+pr!", None, SINGAPORE), ("https://plus.codes/6PH57VP3%2BPR", None, SINGAPORE), ("7VP3+PR Singapore", (1.35, 103.99), SINGAPORE), ("7VP3+PR", (0.99, 104.1), SINGAPORE),
          ("8FVC9G8F+6X", None, (47.36559, 8.52500)), ("9G8F+6X Z\u00fcrich", ZURICH, (47.36559, 8.52500)), ("8F+6X", (47.36, 8.53), (47.36559, 8.52500)), ("8FVC9G8F+6XQ", None, (47.36558, 8.52503)),
          ("-2,15470 117,49530", None, (-2.1547, 117.4953)), ("XX222222+22", None, None), ("+62 811", None, None), ("22+22 A", None, "short"), ("7VP3+PR", None, "short")]


def test_plus_codes():
    for text, near, wanted in PASTED:
        if wanted == "short":
            with pytest.raises(positions.NeedsTown):
                positions.read(text, near)
        elif wanted:
            assert positions.read(text, near) == pytest.approx(wanted, abs=.0001), text


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_the_map_reads_the_same():
    run = """const given = JSON.parse(require("fs").readFileSync(0, "utf8")); globalThis.document = {querySelectorAll: () => []};
        const Position = new Function(given.script + "; return Position;")();
        console.log(JSON.stringify(given.pasted.map(([text, near]) => Position.read(text, near))));"""
    script = (Path(mahjongnet.__file__).parent / "static" / "map.js").read_text(encoding="utf-8")
    done = subprocess.run([shutil.which("node"), "-e", run], input=json.dumps({"script": script, "pasted": PASTED}), capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    for (text, near, _), found in zip(PASTED, json.loads(done.stdout)):
        if found == "short":
            with pytest.raises(positions.NeedsTown):
                positions.read(text, near)
        else:
            assert positions.read(text, near) == (found and pytest.approx(found, abs=.00001)), text


def test_a_short_plus_code_needs_a_town(boss):
    where = {"country": "Singapore", "province": "", "city": "Singapore"}
    assert "short one" in boss.submit("/venues/new", **CAFE | where, at="7VP3+PR").text
    add(boss, **where, at="6PH57VP3+PR")
    add(boss, **where | {"name": "Lain"}, at="8V22+22 Singapore")                                    # there's one in the same city by now
    with SessionLocal() as db:
        assert [(round(v.lat, 1), round(v.lon, 1)) for v in db.scalars(select(Venue))] == [(1.3, 103.9), (1.3, 103.9)]


def test_any_place_in_the_box(boss, browser):
    """A tournament's place: a venue, or whatever somebody writes."""
    path = add(boss)

    def where(**values):
        t = a_tournament(boss, 0, **values)
        with SessionLocal() as db:
            found = db.scalars(select(Tournament).order_by(Tournament.id.desc())).first()
            return t, found.place, str(found.venue_id or "")
    assert where(place="Warung Bu Siti, Jl. Mawar 3")[1:] == ("Warung Bu Siti, Jl. Mawar 3", "")
    assert where(place="Kopi Naga, Tanjung Redeb")[1:] == ("Kopi Naga, Tanjung Redeb", number(path))                         # written out
    assert where(place="Kopi Naga")[1:] == ("Kopi Naga", "")         # that could be another one
    t, *found = where(place="Warung Bu Siti", venue=number(path))    # they chose one, and then wrote something else
    assert found == ["Warung Bu Siti", ""]
    assert 'value="Warung Bu Siti"' in boss.get(f"{t}/settings").text and 'data-chosen=""' in boss.get(f"{t}/settings").text
    page = boss.get(f"/c/jakarta/new?venue={number(path)}").text
    assert 'value="Kopi Naga, Tanjung Redeb"' in page and f'data-chosen="{number(path)}"' in page


def test_steps_of_the_form(boss):
    page = boss.get("/c/jakarta/new").text
    assert page.count("data-part>") == 6 and "data-stepped" in page and "forms.js" in page
    wrong = boss.submit("/c/jakarta/new", name="", date="2027-01-09")    # everything on one page, to see what's wrong
    assert wrong.status_code == 400 and "data-stepped" not in wrong.text and "Seating, ranking and scoring" in wrong.text


def test_an_admin_gives_it_to_any_club(browser):
    """With their powers on, also one that they don't run."""
    from conftest import PASSWORD
    admin, boss = browser("admin1"), browser("budi")
    a_club(boss)
    path = add(boss)
    assert admin.submit(f"{path}/edit", **CAFE | {"club": "jakarta"}).status_code == 403
    own = add(admin, name="Teh Naga")
    assert '<option value="jakarta"' not in admin.get(f"{own}/edit").text and admin.submit(f"{own}/edit", **CAFE | {"name": "Teh Naga", "club": "jakarta"}).status_code == 400
    admin.submit("/admin", password=PASSWORD, next="/")
    for place, name in ((path, "Kopi Naga"), (own, "Teh Naga")):
        assert '<option value="jakarta"' in admin.get(f"{place}/edit").text
        assert admin.submit(f"{place}/edit", **CAFE | {"name": name, "club": "jakarta"}).status_code == 303
        assert place in browser().get("/c/jakarta").text
    assert boss.submit(f"{own}/edit", **CAFE | {"name": "Teh Naga", "club": "jakarta", "about": "Baru"}).status_code == 303      # its organizers can change it now
    with SessionLocal() as db:
        assert [n.about for n in db.scalars(select(AdminNote).where(AdminNote.what == "venue"))] == ["Kopi Naga", "Teh Naga"]
