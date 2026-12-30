"""The clock of a round, and the big screen."""

import json
import re
import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

import mahjongnet
from mahjongnet.db import SessionLocal
from mahjongnet.models import Round, utcnow
from test_play import WIN, Event, send
from test_web import a_club, a_tournament


def left():
    with SessionLocal() as db:
        r = db.scalars(select(Round).order_by(Round.id.desc())).first()
        return r.seconds_left, r.clock_ends is not None


def turn(b, event, action, n=1, **more):
    return b.submit(f"{event.path}/round/{n}/clock", action=action, **more)


def test_the_clock(browser):
    event = Event(browser)
    b, page = event.boss, f"{event.path}/round/1"
    assert left() == (3600, False)                                   # it waits until everyone has found their table
    assert 'data-left="3600"' in b.get(page).text and "60:00" in b.get(page).text
    assert turn(b, event, "start").status_code == 303
    seconds, running = left()
    assert running and 3590 <= seconds <= 3600
    for path in (page, event.path, event.table(), f"{event.path}/screen"):
        assert re.search(r'data-ends="[\dT:.-]+Z"', event.browser().get(path).text), path                 # for everyone
    with SessionLocal() as db:
        ends = db.scalars(select(Round)).one().clock_ends
        turn(b, event, "start")                                      # tapped twice
        db.expire_all()
        assert db.scalars(select(Round)).one().clock_ends == ends
    turn(b, event, "more")
    assert 3890 <= left()[0] <= 3900
    turn(b, event, "less")
    turn(b, event, "less")
    assert 3290 <= left()[0] <= 3300 and left()[1]
    turn(b, event, "pause")
    assert left()[0] <= 3300 and not left()[1]
    turn(b, event, "set", minutes="3")
    turn(b, event, "less")
    assert left() == (0, False) and "disabled" in b.get(page).text
    assert "Time" in b.get(page).text


def test_time_that_is_up(browser):
    event = Event(browser)
    turn(event.boss, event, "start")
    with SessionLocal() as db:
        db.scalars(select(Round)).one().clock_ends = utcnow() - timedelta(minutes=2)
        db.commit()
    assert left() == (0, True) and "0:00" in event.boss.get(event.path).text
    assert send(event.scorer(), event.table(), **WIN).status_code == 200                                     # hands can still be entered
    turn(event.boss, event, "more")
    assert 290 <= left()[0] <= 300 and left()[1]                      # from now on, not from when it was up


def test_who_and_when(browser):
    event = Event(browser, minutes="")
    b, page = event.boss, f"{event.path}/round/1"
    assert left() == (None, False) and 'role="timer"' not in b.get(page).text
    assert turn(b, event, "start").status_code == 400
    for wrong in ("", "0", "601", "x", "-5", "1.5"):
        assert turn(b, event, "set", minutes=wrong).status_code == 400, wrong
    assert turn(b, event, "whatever").status_code == 400
    assert turn(b, event, "set", minutes="45").status_code == 303 and left() == (2700, False)
    assert turn(b, event, "whatever").status_code == 400
    player = browser("sari")
    assert turn(player, event, "start").status_code == 403 and "/clock" not in player.get(page).text
    assert left() == (2700, False)
    b.submit("/c/jakarta/people", username="sari", role="referee")
    assert turn(player, event, "start").status_code == 303 and left()[1]
    turn(b, event, "remove")
    assert left() == (None, False)
    turn(b, event, "set", minutes="45")
    turn(b, event, "start")
    b.submit(f"{page}/close", sure="1")
    assert not left()[1] and turn(b, event, "start").status_code == 409
    for path in (page, event.path, f"{event.path}/screen"):
        assert 'role="timer"' not in b.get(path).text


def test_pages_hear_of_it(browser):
    """A page that asks whether it's still right gets the new clock."""
    event = Event(browser)
    b, path = event.browser(), f"{event.path}/screen"
    stamp = re.search(r'data-stamp="([^"]+)"', b.get(path).text)[1]
    assert b.get(path, headers={"X-Live": stamp}).status_code == 304
    turn(event.boss, event, "start")
    assert b.get(path, headers={"X-Live": stamp}).status_code == 200


def test_the_big_screen(browser):
    browser("admin1")
    b = browser("budi")
    a_club(b)
    path = a_tournament(b, 9)
    guest = browser()
    views = lambda: re.findall(r'data-view="(\w+)"', guest.get(f"{path}/screen").text)
    assert views() == ["players"]
    b.submit(f"{path}/round/1/draw", seating="random")
    assert views() == ["players"]                                    # only officials see the draft
    b.submit(f"{path}/round/1/start")
    assert views() == ["seats"]                                      # everybody still has nothing
    assert send(b, f"{path}/round/1/table/1", **WIN).status_code == 200
    assert views() == ["seats", "board"]
    page = guest.get(f"{path}/screen").text
    assert "Round 1 of 3" in page and "Sitting out" in page and page.count('class="table"') == 2 and "<svg" in page
    b.submit(f"{path}/round/1/close", sure="1")
    assert views() == ["board"] and "Round 1 is over" in guest.get(f"{path}/screen").text
    b.submit(f"{path}/finish", done="1")
    assert "Final results" in guest.get(f"{path}/screen").text
    assert guest.get("/tournament/999/screen").status_code == 404


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_what_stays_in_place():
    """A tap leaves the page where it is, but not one on a link to another place on the page."""
    site = (Path(mahjongnet.__file__).parent / "static" / "site.js").read_text(encoding="utf-8")
    run = """
        globalThis.document = {addEventListener() {}, querySelectorAll: () => []}; globalThis.addEventListener = () => {};
        const waiting = []; globalThis.requestAnimationFrame = f => waiting.push(f);
        const Site = new Function(require("fs").readFileSync(0, "utf8") + "; return Site;")(), found = [];
        for (const fits of ["summary", "a[href^='#']"]) {
          const el = {closest: what => what.split(", ").includes(fits) || what.includes("summary") ? el : null, getBoundingClientRect: () => ({top: 0}), parentElement: null};
          Site.held = null;
          Site.tapped({target: el});
          found.push(Boolean(Site.held));
        }
        console.log(JSON.stringify(found));"""
    done = subprocess.run([shutil.which("node"), "-e", run], input=site, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [True, False]


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_a_wrong_clock_on_the_phone():
    """The time that's left follows the server's clock."""
    site = (Path(mahjongnet.__file__).parent / "static" / "site.js").read_text(encoding="utf-8")
    run = """
        globalThis.document = {addEventListener() {}, querySelectorAll: () => []}; globalThis.addEventListener = () => {};
        const Clock = new Function(require("fs").readFileSync(0, "utf8") + "; return Clock;")();
        const now = Date.now(), at = ms => new Date(now + ms), found = [];
        for (const wrong of [0, 3600e3, -86400e3]) {                 // the server's time, as this device sees it
          Clock.set(at(-wrong).toUTCString());
          found.push(Clock.left({dataset: {ends: at(-wrong + 600e3).toISOString()}}), Clock.left({dataset: {ends: at(-wrong - 60e3).toISOString()}}));
        }
        found.push(Clock.left({dataset: {left: "90"}}));
        console.log(JSON.stringify(found));"""
    done = subprocess.run([shutil.which("node"), "-e", run], input=site, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    *found, still = json.loads(done.stdout)
    assert still == 90 and all(597 <= n <= 602 for n in found[::2]) and found[1::2] == [0, 0, 0], found
