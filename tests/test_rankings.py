"""Leaderboards of everyone's points: on the server, and in a club."""

import re

from sqlalchemy import select

from mahjongnet import rankings
from mahjongnet.db import SessionLocal
from mahjongnet.models import CasualGame, Club, Entry, Tournament, User
from test_casual import opened, send
from test_play import WIN, event  # noqa: F401  (a fixture)


def board(**options):
    club = options.pop("club", None)
    with SessionLocal() as db:
        found = rankings.board(db, db.scalar(select(Club).where(Club.name == club)) if club else None, **options)
        return [(line.rank, line.name, line.tournament, line.casual, line.total) for line in found.lines]


def played(b, names, n, end=True, **values):
    """A casual game with one hand, which the first wins from the second."""
    path = opened(b, names, **values)
    with SessionLocal() as db:
        who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
    assert send(b, path, n, who=who, **WIN).status_code == 200
    if end:
        b.submit(f"{path}/end", ended="1")
    return path


def test_boards(event):  # noqa: F811
    boss, sari = event.boss, event.browser("sari")
    with SessionLocal() as db:                                       # one of the players has an account
        t = db.get(Tournament, 1)
        seats = [s.entry_id for s in sorted((s for s in t.rounds[0].seats if s.table == 1), key=lambda s: s.seat)]
        entry, name = db.get(Entry, seats[1]), db.get(Entry, seats[0]).name
        entry.user_id, club = db.scalar(select(User.id).where(User.username == "sari")), t.club.name
        db.commit()
    assert boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"}).status_code == 200
    assert board() == []                                             # it isn't over
    boss.submit(f"{event.path}/round/1/close", sure="1")
    boss.submit(f"{event.path}/finish", done="1")
    assert board()[0] == (1, name, 210, None, 210) and (4, "sari", -160, None, -160) in board()
    path = played(sari, ["@sari", name, "Joko", "Dewi"], 2, club="-")
    assert board(local=True) == [(1, "sari", -160, 210, 50)]
    # Somebody without an account is another person outside the club.
    assert {(line[2], line[3]) for line in board() if line[1] == name} == {(210, None), (None, -160)}
    assert board(club=club)[-1] == (4, "sari", -160, None, -160) and "Joko" not in str(board(club=club))
    boss.submit(f"/c/{club}/people", username="sari", role="member")
    played(sari, ["@sari", name, "Joko", "Dewi"], 3, club=club)
    assert (1, "sari", -160, 210, 50) in [(1, *line[1:]) for line in board(club=club)] and [line[2:] for line in board(club=club) if line[1] == name] == [(210, -160, 50)]
    # By casual points, those who have none are last, whichever way it's sorted.
    down, up = board(by="casual"), board(by="casual", up=True)
    assert down[0][:2] == (1, "sari") and up[0][3] == -160 and down[-1][3] is up[-1][3] is None and down[-1][0] is None
    # A game that's played on after all doesn't count until it's over again.
    sari.submit(f"{path}/end")
    assert board(local=True) == [(1, "sari", -160, 210, 50)]
    sari.submit(f"{path}/end", ended="1")
    assert board(local=True) == [(1, "sari", -160, 420, 260)]
    sari.submit(f"{path}/delete", sure="1")
    assert board(local=True) == [(1, "sari", -160, 210, 50)]


def test_pages(browser, monkeypatch):
    budi, guest = browser("budi"), browser()
    budi.submit("/new-club", title="Klub Bogor", name="bogor")
    assert "There are none yet" in guest.get("/leaderboard").text and 'href="/leaderboard"' in guest.get("/more").text
    played(budi, ["@budi", "<b>Ani", "Joko", "Dewi"], 1, club="bogor")
    played(budi, ["@budi", "Ani", "Joko", "Dewi"], 2, club="bogor")
    played(budi, ["@budi", "Ani", "Joko", "Dewi"], 3, club="-", ruleset="orama-108", end=False)
    page = guest.get("/leaderboard").text
    assert "+420" in page and "&lt;b&gt;Ani" in page and "Klub Bogor" in page and 'href="/c/bogor/leaderboard"' in page and "ORAMA" not in page
    assert 'aria-sort="descending"' in page and "Joko" not in guest.get("/leaderboard?players=local").text
    links = [link.replace("&amp;", "&") for link in re.findall(r'<a href="(/leaderboard\?[^"]+)"', page)]
    assert len(links) == 10 and all(guest.get(link).status_code == 200 for link in links)
    assert 'aria-sort="ascending"' in guest.get(next(link for link in links if "by=total&order=up" in link)).text
    assert guest.get('/leaderboard?players="><&rules=bridge&by=__class__&order=x').status_code == 200
    club = guest.get("/c/bogor/leaderboard").text
    assert "+420" in club and "Only those of this club" in club and guest.get("/c/nowhere/leaderboard").status_code == 404
    monkeypatch.setattr(rankings, "PER_PAGE", 2)
    first, second = guest.get("/leaderboard").text, guest.get("/leaderboard?page=2").text
    assert "budi" in first and "page=2" in first and "budi</a>" not in second and "Previous" in second


def test_the_ruleset_that_is_played_most(browser):
    budi = browser("budi")
    for n, rules in enumerate(("mcr", "orama-108", "orama-108"), 1):
        path = opened(budi, ["@budi", "Ani", "Joko", "Dewi"], ruleset=rules)
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
        assert send(budi, path, n, who=who, winner=0, discarder=None, points=10).status_code == 200
        budi.submit(f"{path}/end", ended="1")
    with SessionLocal() as db:
        found = rankings.board(db)
    assert (found.ruleset, list(found.rulesets)) == ("orama-108", ["mcr", "orama-108"]) and board()[0] == (1, "budi", None, 160, 160)
    assert board(ruleset="mcr")[0][3] == 54
    page = budi.get("/leaderboard?rules=mcr").text
    assert re.search('aria-current="page">(<svg.*?</svg> ?)?MCR', page) and "+54" in page


def hands_in(browser, *games, ruleset="orama-108", club="bogor"):
    """Finished games of a club's four. Each is a list of who wins how many points, which they draw themselves."""
    budi = browser("budi")
    if budi.get("/c/bogor").status_code == 404:
        budi.submit("/new-club", title="Klub Bogor", name="bogor")
    for names, hands in games:
        path = opened(budi, names, ruleset=ruleset, club=club)
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
        for n, (winner, points) in enumerate(hands, 1):
            assert send(budi, path, n, who=who, winner=winner, discarder=None, points=points).status_code == 200
        budi.submit(f"{path}/end", ended="1")
    return budi


def test_averages(browser):
    """In ORAMA whoever plays the most has the most points, even if others play better."""
    often, rarely = ["@budi", "Ani", "Joko", "Dewi"], ["Eka", "Fitri", "Gita", "Hadi"]
    budi = hands_in(browser, (often, [(0, 10), (1, 10)] * 10), (rarely, [(0, 10)] * 16), (["Wati", "Yanti", "Zaki", "Umar"], [(0, 10)] * 2))
    with SessionLocal() as db:
        usual, total = rankings.board(db), rankings.board(db, average=False)
        assert usual.average and usual.enough == 16 and not total.average and total.enough == 0
        by_name = {line.name: line for line in usual.lines}
        assert (by_name["Eka"].rank, by_name["Eka"].total, by_name["Eka"].hands("total")) == (1, 16 * by_name["Wati"].total // 2, 16)
        assert by_name["budi"].hands("casual") == 20 and by_name["budi"].value("total", True) == by_name["Eka"].value("total", True) / 2 and by_name["budi"].rank == 2
        assert by_name["Wati"].rank is None and by_name["Wati"].value("total", True) == by_name["Eka"].value("total", True)         # too few hands
    page = budi.get("/leaderboard").text
    assert "Average per hand" in page and "It takes 16 hands" in page and "16 hands</span>" in page and "Overall" in page and "Nobody loses points" in page
    total = budi.get("/leaderboard?show=total").text
    assert "It takes" not in total and "Overall" not in total and budi.get("/leaderboard?show=x").status_code == 200
    assert budi.get("/leaderboard?by=casual&order=up").text.index("budi") < budi.get("/leaderboard?by=casual&order=up").text.index("Eka")


def test_few_hands_so_far(browser):
    """Somebody is first from the start."""
    hands_in(browser, (["@budi", "Ani", "Joko", "Dewi"], [(0, 10)] * 3))
    with SessionLocal() as db:
        found = rankings.board(db)
        assert found.enough == 3 and found.lines[0].rank == 1


def test_a_total_stays_usual(browser):
    budi = hands_in(browser, (["@budi", "Ani", "Joko", "Dewi"], [(0, 10)]), ruleset="mcr")
    page = budi.get("/leaderboard").text
    assert "+54" in page and "Nobody loses points" not in page and "+54.0" in budi.get("/leaderboard?show=average").text
    assert 'show=average&amp;' not in page.split("What to show")[0].split("Whose points")[-1]


def test_a_season_by_average(browser):
    from datetime import date, timedelta
    budi = hands_in(browser, (["@budi", "Ani", "Joko", "Dewi"], [(0, 10), (1, 10)] * 10), (["Eka", "Fitri", "Gita", "Hadi"], [(0, 10)] * 16))
    today = date.today()
    budi.submit("/c/bogor/seasons", title="Musim 1", starts=(today - timedelta(days=9)).isoformat(), ends=(today + timedelta(days=9)).isoformat(), counts="total", least="")
    club, page = budi.get("/c/bogor").text, budi.get("/c/bogor/leaderboard?season=1").text
    assert " per hand" in club and club.index("Eka") < club.index("Ani</th>") and "also decides who wins the season" in page
    from mahjongnet.models import Season
    with SessionLocal() as db:
        db.scalar(select(Season)).ends = (today - timedelta(days=1)).isoformat()
        for game in db.scalars(select(CasualGame)):
            game.created_at -= timedelta(days=3)
        db.commit()
    hall = budi.get("/c/bogor/hall-of-fame").text
    assert "Eka" in hall.split("Season champions")[1].split("</ul>")[0] and " per hand" in hall


def test_a_tournament_by_average(event):  # noqa: F811
    assert event.boss.post(f"{event.path}/round/1/table/1/hands", json={"id": "phone-hand-1", **WIN}, headers={"X-MahjongNet": "1"}).status_code == 200
    event.boss.submit(f"{event.path}/round/1/close", sure="1")
    event.boss.submit(f"{event.path}/finish", done="1")
    with SessionLocal() as db:
        first = rankings.board(db, average=True).lines[0]
        assert (first.value("tournament", True), first.hands("total"), first.casual) == (210.0, 1, None)


def riichi_games(browser):
    """One hand and four hands. In each hand the first draws 1 han with 30 fu as the dealer: 500 from everybody."""
    budi = browser("budi")
    budi.submit("/new-club", title="Klub Bogor", name="bogor")
    for names, hands, options in ((["@budi", "Ani", "Joko", "Dewi"], 1, {"uma": "30-10", "oka": "20"}), (["Eka", "Fitri", "Gita", "Hadi"], 4, {"uma": "15-5"})):
        path = opened(budi, names, ruleset="riichi", club="bogor", **options)
        with SessionLocal() as db:
            who = [p.id for p in db.scalar(select(CasualGame).where(CasualGame.code == path[6:])).seated]
        for n in range(1, hands + 1):
            assert send(budi, path, n, who=who, winner=0, discarder=None, han=1, fu=30, riichi=[]).status_code == 200
        budi.submit(f"{path}/end", ended="1")
    return budi


def test_uma_and_oka_are_not_in_an_average(browser):
    """They come once in a game, so that few hands would make a lot of them."""
    budi = riichi_games(browser)
    with SessionLocal() as db:
        by_name = {line.name: line for line in rankings.board(db, average=True).lines}
        first, longer = by_name["budi"], by_name["Eka"]
        assert first.total == 1500 + 30_000 + 15_000 and first.value("total", True) == first.value("casual", True) == 1500.0
        # With one more counter in each hand: 300 more.
        assert longer.total == 4 * 1500 + 300 * (1 + 2 + 3) + 15_000 and longer.value("total", True) == 1950.0
        assert sum(line.value("total", True) * line.hands("total") for line in by_name.values()) == 0
    assert "Uma and oka are in the total" in budi.get("/leaderboard?show=average").text and "Uma and oka are in the total" not in budi.get("/leaderboard").text


def test_a_riichi_tournament_by_average():
    from types import SimpleNamespace as Some
    from unittest.mock import patch
    player = Some(id=7, user_id=None, actor_id=None, name="Ani", kind="player")
    table = Some(seats=[Some(entry_id=7)], hands=[1, 2, 3, 4])
    t = Some(entries=[player], started=[Some(game_tables=[table])], ranking={"ranking": "uma"})
    with patch.object(rankings.tournaments, "totals", return_value=[Some(player=player, points=19_000.0, raw=4000.0, rounds=(19_000.0,))]):
        assert rankings._of_tournament(t) == [(None, None, "Ani", None, 19_000, 4, 4000)]
