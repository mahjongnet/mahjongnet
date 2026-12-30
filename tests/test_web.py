import re
from datetime import date

from sqlalchemy import select

from conftest import PASSWORD
from mahjongnet import tournaments
from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
from mahjongnet.models import Club, Entry, Penalty, Seat, Tournament

RULES = {"name": "Piala Jakarta", "date": date.today().isoformat(), "place": "Glodok", "rounds_planned": "3", "hands": "8", "minutes": "60",
         "seating": "random", "score_entry": "table", "ranking": "square-root", "ties": "raw-total", "penalties": "raw",
         "minimum": "0", "listed_limit": "full"}
AP = {"accept": "application/activity+json"}


def a_club(b):
    assert b.submit("/new-club", title="Klub Jakarta", name="jakarta", description="Tiap Sabtu").headers["location"] == "/c/jakarta"


def a_tournament(b, n=8, **values):
    r = b.submit("/c/jakarta/new", **RULES | values)
    path = r.headers["location"].removesuffix("/players")
    if n:
        assert b.submit(f"{path}/players", names="\n".join(f"Player {i}" for i in range(1, n + 1))).status_code == 303
    return path


# ---- accounts

def test_accounts(browser):
    b = browser("budi")
    assert "budi" in b.get("/settings").text and "Log out" in b.get("/").text
    b.submit("/logout")
    assert b.get("/settings").headers["location"] == "/login?next=%2Fsettings"
    assert b.submit("/login", username="budi", password="wrong wrong").status_code == 403
    assert b.submit("/login", username="Budi", password=PASSWORD, next="//evil.example").headers["location"] == "/"
    for name, password in (("budi", PASSWORD), ("x", PASSWORD), ("admin", PASSWORD), ("sari", "short"), ("sari", "password1"), ("mahjongfan", "mahjongfan1")):
        assert browser().submit("/register", username=name, password=password).status_code == 400


def test_guessing_passwords(browser):
    browser("budi")
    b = browser()
    for _ in range(5):
        assert b.submit("/login", username="budi", password="wrong wrong").status_code == 403
    assert b.submit("/login", username="budi", password=PASSWORD).status_code == 429


def test_changing_a_password(browser):
    b, elsewhere = browser("budi"), browser()
    elsewhere.submit("/login", username="budi", password=PASSWORD)
    assert b.submit("/settings/password", old="wrong wrong", new="green dragon 14").status_code == 403
    assert b.submit("/settings/password", old=PASSWORD, new="green dragon 14").status_code == 303
    assert b.get("/settings").status_code == 200 and elsewhere.get("/settings").status_code == 303


def test_forms_need_their_token(browser):
    b = browser("budi")
    assert b.post("/new-club", data={"title": "x", "name": "xx", "csrf": "no"}).status_code == 403


# ---- clubs

def test_clubs(browser):
    b, other = browser("budi"), browser("sari")
    a_club(b)
    page = browser().get("/c/jakarta").text
    assert "Klub Jakarta" in page and "!jakarta@testserver" in page and "New tournament" not in page
    assert b.submit("/new-club", title="Again", name="jakarta").status_code == 400
    assert b.submit("/new-club", title="A person", name="sari").status_code == 400                    # one pool of names
    assert browser().submit("/register", username="jakarta", password=PASSWORD).status_code == 400
    assert other.get("/c/jakarta/new").status_code == other.submit("/c/jakarta/settings", title="Mine").status_code == 403


def test_roles(browser):
    browser("admin1")                                                # the first is the server's admin
    b, other = browser("budi"), browser("sari")
    a_club(b)
    assert b.submit("/c/jakarta/people", username="nobody", role="referee").status_code == 400
    b.submit("/c/jakarta/people", username="@sari", role="referee")
    path = a_tournament(b)
    b.submit(f"{path}/round/1/draw", seating="random")
    assert other.get(f"{path}/round/1").status_code == 200           # a referee sees drafts, but doesn't change them
    assert other.submit(f"{path}/round/1/start").status_code == 403
    assert b.submit("/c/jakarta/people", username="budi", role="referee").status_code == 400           # the last organizer
    b.submit("/c/jakarta/people", username="sari", role="organizer")
    assert b.submit("/c/jakarta/people", username="budi", role="").headers["location"] == "/c/jakarta"
    assert other.get("/c/jakarta/settings").status_code == 200 and b.get("/c/jakarta/settings").status_code == 403


def test_other_servers(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    for resource in ("acct:jakarta@testserver", "acct:!jakarta@testserver", "http://testserver/c/jakarta"):
        links = b.get("/.well-known/webfinger", params={"resource": resource}).json()["links"]
        assert links[1]["href"] == "http://testserver/c/jakarta"
    for resource in ("acct:jakarta@elsewhere", "acct:nobody@testserver", "", "http://testserver/x/jakarta"):
        assert b.get("/.well-known/webfinger", params={"resource": resource}).status_code == 404
    club, person, event = (b.get(p, headers=AP) for p in ("/c/jakarta", "/u/budi", path))
    assert club.headers["content-type"].startswith("application/activity+json")
    assert (club.json()["type"], person.json()["type"], event.json()["type"]) == ("Group", "Person", "Event")
    assert club.json()["id"] == event.json()["attributedTo"] == "http://testserver/c/jakarta"
    assert "PRIVATE" not in club.text + person.text and "Player 1" not in event.text
    for address in (club.json()["outbox"], club.json()["followers"], person.json()["outbox"]):
        assert b.get(address).json()["totalItems"] == 0
    assert b.post(club.json()["inbox"], json={}).status_code == 403          # it has no address that others could reach
    assert b.get(b.get("/.well-known/nodeinfo").json()["links"][0]["href"]).json()["software"]["name"] == "mahjongnet"


# ---- tournaments

def test_choosing_rules(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 0, ranking="raw", minimum="5", minutes="", keep="1")
    page = browser().get(path).text
    assert "Raw points" in page and "5 points" in page and "No limit" in page
    form = b.get("/c/jakarta/new").text                              # they're where the next one starts
    assert re.search(r'value="raw" checked', form) and re.search(r'name="minimum" value="5" checked', form)
    for wrong in ({"name": " "}, {"date": "soon"}, {"rounds_planned": "0"}, {"hands": "x"}, {"hands": "٣"}, {"ranking": "luck"}):
        r = b.submit("/c/jakarta/new", **RULES | {"place": "Kept"} | wrong)
        assert r.status_code == 400 and "Kept" in r.text


def test_players(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 0)
    b.submit(f"{path}/players", names="1. Budi\n2) Sari\n\n  - Wei \n3 Dragons\nbudi\n<b>x</b>")
    page = b.get(f"{path}/players").text
    assert "More than one player has this name: budi" in page and "&lt;b&gt;x" in page
    with SessionLocal() as db:
        entries = db.scalars(select(Entry).order_by(Entry.number)).all()
    assert [(e.number, e.name) for e in entries] == [(1, "Budi"), (2, "Sari"), (3, "Wei"), (4, "3 Dragons"), (5, "budi"), (6, "<b>x</b>")]
    b.submit(f"{path}/players/{entries[1].id}", name="Sari S.", kind="substitute")
    b.submit(f"{path}/players/{entries[5].id}", action="remove")
    page = browser().get(path).text
    assert "Sari S." in page and "Substitute" in page and "&lt;b&gt;x" not in page and "(4)" in page
    assert browser("wei").submit(f"{path}/players", names="Me").status_code == 403


def test_a_round(browser):
    b, guest = browser("budi"), browser()
    a_club(b)
    path = a_tournament(b, 9)
    assert b.submit(f"{path}/round/1/draw", seating="random").headers["location"] == f"{path}/round/1"
    assert guest.get(f"{path}/round/1").status_code == 404 and "round/1" not in guest.get(path).text
    page = b.get(f"{path}/round/1").text
    assert "Table 2" in page and "Table 3" not in page and "Sitting out" in page

    with SessionLocal() as db:
        a, z = db.scalar(select(Seat).where(Seat.table == 1, Seat.seat == 0)), db.scalar(select(Seat).where(Seat.table == 0))
    b.submit(f"{path}/round/1/swap", one=a.id, other=z.id)
    with SessionLocal() as db:
        assert (db.get(Seat, a.id).table, db.get(Seat, z.id).table, db.get(Seat, z.id).seat) == (0, 1, 0)
    assert b.submit(f"{path}/round/1/swap", one=a.id, other=a.id).status_code == 400

    assert b.submit(f"{path}/round/2/draw", seating="random").status_code == 409                       # an old page
    b.submit(f"{path}/round/1/start")
    assert "Table 1" in guest.get(f"{path}/round/1").text and "Round 1 of 3" in guest.get(path).text
    for what in ("start", "draw", "swap"):
        assert b.submit(f"{path}/round/1/{what}", seating="random", one=a.id, other=z.id).status_code == 409
    assert b.submit(f"{path}/round/2/draw", seating="random").status_code == 400                       # round 1 is still open
    assert b.submit(f"{path}/round/1/close").status_code == 400                                        # nobody has played
    b.submit(f"{path}/round/1/close", sure="1")
    for n in (2, 3):
        b.submit(f"{path}/round/{n}/draw", seating="random")
        b.submit(f"{path}/round/{n}/start")
        b.submit(f"{path}/round/{n}/close", sure="1")
    assert b.submit(f"{path}/round/4/draw", seating="random").status_code == 400


def test_changing_players_drops_the_draft(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    b.submit(f"{path}/round/1/draw", seating="random")
    with SessionLocal() as db:
        first = db.scalar(select(Entry.id))
    b.submit(f"{path}/players/{first}", action="remove")
    assert "has to be drawn again" in b.get(f"{path}/players").text and b.get(f"{path}/round/1").status_code == 404
    b.submit(f"{path}/round/1/draw", seating="random")
    b.submit(f"{path}/round/1/start")
    with SessionLocal() as db:
        seated = db.scalar(select(Seat.entry_id).where(Seat.table == 1))
    assert b.submit(f"{path}/players/{seated}", action="remove").status_code == 400
    assert b.submit(f"{path}/players/{seated}", name="Gone", kind="withdrawn").status_code == 303
    b.submit(f"{path}/round/1/close", sure="1")
    b.submit(f"{path}/round/2/draw", seating="random")
    assert "Gone" not in b.get(f"{path}/round/2").text.split("Table 1")[1].split("Change two seats")[0]


def test_by_score_uses_results(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 8)
    b.submit(f"{path}/round/1/draw", seating="score")
    b.submit(f"{path}/round/1/start")
    with SessionLocal() as db:
        for seat in db.scalars(select(Seat)):
            seat.points = 90 - 20 * seat.entry.number                # player 1 is best
        db.commit()
    b.submit(f"{path}/round/1/close", sure="1")
    b.submit(f"{path}/round/2/draw", seating="score")
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert [sorted(s.entry.number for s in table) for table in t.draft.tables] == [[1, 2, 3, 4], [5, 6, 7, 8]]
        assert tournaments.leaderboard(t)[0].player is t.entries[0]


def test_ladder(browser):
    b, guest = browser("budi"), browser()
    a_club(b)
    path = a_tournament(b, 12, seating="ladder")
    page = b.get(path).text
    assert re.search(r'value="ladder" selected>Ladder: winners move up a table<', page) and "Balanced: every level at each table" in page
    b.submit(f"{path}/round/1/draw", seating="ladder")
    b.submit(f"{path}/round/1/start")
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        first = [[s.entry_id for s in table] for table in t.rounds[0].tables]
        for table in t.rounds[0].tables:
            for seat, points in zip(table, (30, 10, -10, -30)):
                seat.points = points
        t.rounds[0].penalties.append(Penalty(entry_id=first[1][0], points=100, off="raw", reason="", who="budi"))    # so they're last, and the second is first
        db.commit()
    assert "▲" not in guest.get(f"{path}/screen").text
    b.submit(f"{path}/round/1/close", sure="1")
    b.submit(f"{path}/round/2/draw", seating="ladder")
    (a, second, c, d), (e, f, g, h), (i, j, k, l) = first
    with SessionLocal() as db:
        r = db.scalar(select(Tournament)).draft
        assert [{s.entry_id for s in table} for table in r.tables] == [{a, second, c, f}, {d, g, h, i}, {e, j, k, l}]
        assert {n: by for n, by in r.climbs.items() if by} == {f: 1, d: -1, i: 1, e: -1}
    b.submit(f"{path}/round/2/start")
    for page in (guest.get(f"{path}/screen").text, guest.get(f"{path}/round/2").text):
        assert page.count("▲") == page.count("moved up") == page.count("▼") == 2 and "Ladder: whoever wins a table" in page


def test_balanced_uses_results(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 8)
    b.submit(f"{path}/round/1/draw", seating="balanced")
    b.submit(f"{path}/round/1/start")
    with SessionLocal() as db:
        for seat in db.scalars(select(Seat)):
            seat.points = 90 - 20 * seat.entry.number
        db.commit()
    b.submit(f"{path}/round/1/close", sure="1")
    b.submit(f"{path}/round/2/draw", seating="balanced")
    with SessionLocal() as db:
        r = db.scalar(select(Tournament)).draft
        assert all(sorted((s.entry.number + 1) // 2 for s in table) == [1, 2, 3, 4] for table in r.tables) and not r.climbs


def test_rules_are_fixed_once_a_round_starts(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    b.submit(f"{path}/round/1/draw", seating="random")
    b.submit(f"{path}/settings", **RULES | {"ranking": "raw"})
    assert re.search(r'value="raw" checked', b.get(f"{path}/settings").text)
    b.submit(f"{path}/round/1/start")
    b.submit(f"{path}/settings", **RULES | {"name": "New name", "score_entry": "officials"})
    with SessionLocal() as db:
        t = db.scalar(select(Tournament))
        assert (t.name, t.score_entry, t.ranking["ranking"]) == ("New name", "officials", "raw")


def test_deleting(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    b.submit(f"{path}/round/1/draw", seating="random")
    assert b.submit(f"{path}/delete").status_code == 400
    assert b.submit(f"{path}/delete", sure="1").headers["location"] == "/c/jakarta"
    assert b.get(path).status_code == 404
    with SessionLocal() as db:
        assert not db.scalar(select(Seat)) and not db.scalar(select(Entry)) and db.scalar(select(Club))
    assert a_tournament(b) != path                                   # old links don't lead to another one


def test_only_organizers_delete(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    other = browser("sari")
    assert other.get(f"{path}/delete").status_code == 403 and other.submit(f"{path}/delete", sure="1").status_code == 403
    assert b.get(path).status_code == 200


# ---- everywhere

def test_strange_addresses(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b)
    for address in ("/x", "/tournament/999", f"/tournament/{10**30}", "/c/nobody", "/u/nobody", f"{path}/round/5", f"{path}/round/0"):
        assert b.get(address).status_code == 404
    assert b.get("/tournament/x").status_code == 400
    assert "script-src 'self';" in b.get("/").headers["content-security-policy"]


def test_languages(browser):
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 9, date="2026-12-28")
    b.submit(f"{path}/round/1/draw", seating="random")
    for asked, given in {"in-ID,en;q=0.5": "id", "en-ID,id;q=0.5": "en", "jv-ID,en;q=0.5": "id", "ms-MY": "id", "nl,fr;q=0.5": "en", "": "en"}.items():
        assert f'<html lang="{given}">' in b.get("/", headers={"accept-language": asked}).text
    offer = b.get("/", headers={"accept-language": "en"}).text           # shown to those whose clock is Indonesian, until they've chosen
    assert "Asia/Makassar" in offer and "Mau membaca ini dalam Bahasa Indonesia?" in offer
    b.submit("/language", code="en", back="/")
    assert "Asia/Makassar" not in b.get("/", headers={"accept-language": "en"}).text
    b.submit("/language", code="id", back=path)
    for address in ("/", "/c/jakarta", "/c/jakarta/settings", "/c/jakarta/new", "/new-club", "/settings", path, f"{path}/players",
                    f"{path}/settings", f"{path}/round/1", "/u/budi", "/nothing"):
        page = b.get(address).text
        assert '<html lang="id">' in page and not re.search(r"\b(the|Round|Players|Save|Table)\b", re.sub(r"Player \d", "", page)), address
    assert "28 Desember 2026" in b.get(path).text and "Timur" in b.get(f"{path}/round/1").text


def test_credits_and_source(browser, monkeypatch):
    """What the license asks of every version."""
    monkeypatch.setattr(settings, "source_url", "https://example.com/changed")
    b = browser()
    for address in ("/", "/login", "/nothing"):
        page = b.get(address).text
        assert 'href="https://github.com/mahjongnet/mahjongnet"' in page and "by its contributors" in page
        assert 'href="https://example.com/changed"' in page and "GNU AGPL" in page
    assert b.get("/nodeinfo/2.1").json()["software"]["repository"] == "https://example.com/changed"


def test_menu(browser):
    """Behind the name: somebody's own pages and clubs. Nobody else gets one."""
    b = browser()
    assert 'class="account"' not in b.get("/").text
    b = browser("budi")
    menu = b.get("/log").text.split('class="account"')[1].split("</details>")[0]
    for path in ("/u/budi", "/play", "/calendar", "/settings/notifications", "/settings", "/clubs"):
        assert f'<a href="{path}">' in menu
    assert 'action="/logout"' in menu
    from mahjongnet import accounts, clubs
    from mahjongnet.db import SessionLocal
    with SessionLocal() as db:
        for n in range(5):
            clubs.create(db, accounts.find(db, "budi"), f"club{n}", f"Klub {n}")
    menu = b.get("/log").text.split('class="account"')[1].split("</details>")[0]
    assert "Klub 3" in menu and "Klub 4" not in menu and "All your clubs" in menu and 'id="clubs"' in b.get("/").text


def test_main_menu(browser):
    """The same five ways on every page, and which one they're on."""
    current = lambda b, path: re.findall(r'<a href="([^"]+)" aria-current="(?:page|true)"', b.get(path).text.split('class="places"')[1].split("</nav>")[0])  # noqa: E731
    guest, b = browser(), browser("budi")
    for path, where in (("/", "/"), ("/calendar", "/calendar"), ("/clubs", "/clubs"), ("/more", "/more"), ("/leaderboard", "/more"), ("/patterns/mcr", "/more"), ("/log", "/log"), ("/login", None)):
        assert current(guest, path) == ([where] if where else []), path
    assert current(b, "/play/new") == ["/play"] and current(b, "/settings") == []
    page = guest.get("/more").text
    assert all(f'<a href="{path}">' in page for path in ("/leaderboard", "/hall-of-fame", "/log", "/patterns", "/tools", "/venues")) and 'href="/following"' not in page and 'href="/following"' in b.get("/more").text


def test_clubs_and_their_parts(browser):
    boss = browser("admin1")
    a_club(boss)
    guest, name = browser(), re.search(r'href="(/c/[^"/]+)"', boss.get("/clubs").text)[1]
    assert "Your clubs" in boss.get("/clubs").text and name in guest.get("/clubs").text and "Your clubs" not in guest.get("/clubs").text
    page, seen = boss.get(name).text, guest.get(name).text
    assert f"{name}/settings" in page.split('id="manage"')[1] and 'id="manage"' not in seen and f"{name}/settings" not in seen
    assert f"{name}/leaderboard" in seen.split('id="results"')[1].split("</section>")[0]


def test_share_button(browser):
    """Pages that everybody can open have a button with their address, without anything secret in it."""
    b = browser("budi")
    address = lambda path: re.findall(r'data-copy="([^"]+)" data-share', b.get(path).text)
    assert address("/leaderboard?ruleset=riichi&code=secret") == [settings.base_url + "/leaderboard?ruleset=riichi"]
    assert address("/u/budi") == [settings.base_url + "/u/budi"] and address("/log") == [settings.base_url + "/log"]
    for path in ("/", "/settings", "/messages", "/play", "/play/new", "/calendar", "/u/nobody"):
        assert not address(path)


def test_an_at_before_the_username(browser):
    """The form shows one, so some people type it too."""
    b = browser()
    assert b.submit("/register", username=" @Sari", password=PASSWORD).status_code == 303
    assert "sari" in b.get("/settings").text
    assert browser().submit("/register", username="@@tuti", password=PASSWORD).status_code == 400
    assert browser().submit("/login", username="@sari", password=PASSWORD).status_code == 303


def test_the_password_twice(browser):
    """Only asked for while it's hidden: site.js leaves the second one out otherwise."""
    page = browser().get("/register").text
    assert 'name="repeated"' in page and 'name="repeated"' not in browser().get("/login").text
    for repeated in ("", "another one"):
        r = browser().submit("/register", username="sari", password=PASSWORD, repeated=repeated)
        assert r.status_code == 400 and "the same." in r.text and 'value="sari"' in r.text and PASSWORD not in r.text
    assert browser().submit("/register", username="sari", password=PASSWORD, repeated=PASSWORD).status_code == 303
    assert browser().submit("/register", username="tuti", password=PASSWORD).status_code == 303
