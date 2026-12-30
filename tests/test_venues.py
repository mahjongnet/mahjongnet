"""Venues, and the cities of people and clubs."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from mahjongnet import venues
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
    night = a_night(boss, venue=number(path), every="week")
    t = a_tournament(boss, venue=number(path), date=(date.today() + timedelta(days=3)).isoformat())
    guest = browser()
    for event in (night, t):
        page = guest.get(event).text
        assert path in page and "Kopi Naga, Tanjung Redeb" in page and event in guest.get(path).text
    assert "LOCATION:Kopi Naga\\, Jl. Pemuda 1" in guest.get(f"{t}/calendar.ics").text.replace("\r\n ", "")
    assert "Kopi Naga" in boss.get(f"{t}/settings").text and f'value="{number(path)}" selected' in boss.get(f"{t}/settings").text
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
                                         ("https://www.openstreetmap.org/#map=17/-2.15470/117.49530", (-2.1547, 117.4953)), ("", (None, None))])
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
    for wrong in ("over there", "91.5, 10.5", "https://maps.app.goo.gl/abc"):
        assert boss.submit("/venues/new", **CAFE, at=wrong).status_code == 400


def test_no_maps(boss, monkeypatch):
    from mahjongnet.config import settings
    monkeypatch.setattr(settings, "map_tiles", "")
    path = add(boss, at="-2.1547, 117.4953")
    for page in (boss.get(path), boss.get("/venues"), boss.get(f"{path}/edit")):
        assert "data-pins" not in page.text and "openstreetmap" not in page.headers["content-security-policy"]
