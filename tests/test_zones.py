"""Days and times by the clock of whoever reads them."""

import json
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest

import mahjongnet
from mahjongnet import push, zones
from mahjongnet.db import SessionLocal
from mahjongnet.models import User
from test_club_life import a_night
from test_push import Phone, sent  # noqa: F401
from test_web import a_club

LATE = datetime(2026, 12, 30, 16, 30)                                # in UTC. It's 00:30 on the 31st in Makassar, and 23:30 in Jakarta


def test_by_the_clock_of_the_reader():
    assert zones.clock(LATE) == "16:30 UTC" and zones.current() == ""
    for name, clock, day in (("Asia/Makassar", "00:30", 31), ("Asia/Jakarta", "23:30", 30), ("America/New_York", "11:30", 30)):
        with zones.using(name):
            assert zones.clock(LATE) == zones.clock(LATE.isoformat()) == clock and zones.local(LATE).day == day
            zones.choose("nowhere")
            assert zones.current() == name
            zones.choose("Asia/Tokyo")
            assert zones.clock(LATE) == "01:30"
    for wrong in ("Mars/Base", "../../etc/passwd", "asia/makassar", "", "\0"):
        with zones.using(wrong):
            assert zones.clock(LATE) == "16:30 UTC"
    assert zones.ahead("Asia/Kathmandu", LATE) == 345 and zones.ahead("Europe/Paris", datetime(2026, 7, 1)) == 120


def test_what_can_be_picked():
    groups = zones.offered()
    assert groups[0][0] == "Indonesia" and [name for name, _ in groups[0][1]] == ["Asia/Jakarta", "Asia/Makassar", "Asia/Jayapura"]
    assert groups[0][1][1][1] == "WITA · Makassar (UTC+8)"
    every = [name for _, names in groups for name, _ in names]
    assert len(every) == len(set(every)) and {"America/New_York", "Pacific/Auckland"} < set(every)


def test_pages(browser):
    b = browser("budi")
    with SessionLocal() as db:
        db.query(User).one().created_at = LATE
        db.commit()
    page = lambda: b.get("/admin/people").text                       # noqa: E731
    b.submit("/admin", next="/")
    assert "Joined 30 December 2026" in page()
    b.cookies.set("zone", "Asia%2FMakassar")                         # what static/site.js does
    assert "Joined 31 December 2026" in page() and 'data-zone=' not in page()
    assert b.submit("/settings/timezone", zone="America/New_York").status_code == 303
    assert "Joined 30 December 2026" in page() and 'data-zone="America/New_York"' in page()
    assert '<option value="America/New_York" selected>' in b.get("/settings").text
    assert b.submit("/settings/timezone", zone="Mars/Base").status_code == 400
    b.submit("/settings/timezone", zone="")
    assert "Joined 31 December 2026" in page()


def test_today(browser, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(f"{LATE}+00:00").astimezone(tz)
    monkeypatch.setattr(zones, "datetime", Clock)
    with zones.using("Asia/Makassar"):
        assert zones.today() == date(2026, 12, 31)
    with zones.using("Asia/Jakarta"):
        assert zones.today() == date(2026, 12, 30)


def test_reminders_by_the_zone_they_picked(browser, sent, monkeypatch):  # noqa: F811
    browser("admin1")
    budi, sari = browser("budi"), browser("sari")
    a_club(budi)
    phone = Phone(sari, "sari", offset=0)                            # its clock is wrong
    on = date.today().replace(year=date.today().year + 1, month=6, day=15)
    night = a_night(budi, date=on.isoformat(), time="19:00", until="")
    sari.submit(f"{night}/coming", come="yes")
    sari.submit("/settings/timezone", zone="Asia/Makassar")

    class Today(date):
        @classmethod
        def today(cls):
            return on
    monkeypatch.setattr(push, "date", Today)
    for hour, minute, told in ((7, 59, 0), (8, 0, 1)):               # 16:00 there
        monkeypatch.setattr(push, "utcnow", lambda: datetime(on.year, 6, 15, hour, minute))
        with SessionLocal() as db:
            push.remind(db)
        assert len(sent.to(phone)) == told


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_on_the_phone():
    source = (Path(mahjongnet.__file__).parent / "static" / "site.js").read_text(encoding="utf-8")
    run = "const document = {documentElement: {dataset: {}}, addEventListener() {}}, window = globalThis, addEventListener = () => {};" + re.search(r"const Site = \{.*?\n\};", source, re.S)[0] + """
        const at = new Date("2026-07-01T12:00:00.250Z"), found = [];
        for (const zone of ["Asia/Makassar", "Europe/Paris", "Asia/Kathmandu", "UTC", "Mars/Base", undefined]) {
          document.documentElement.dataset.zone = zone;
          found.push([Site.zone() || null, Site.offset(at)]);
        }
        console.log(JSON.stringify(found));"""
    done = subprocess.run([shutil.which("node"), "-e", run], env={"TZ": "Asia/Tokyo", "PATH": "", "SYSTEMROOT": "C:\\Windows"}, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [["Asia/Makassar", -480], ["Europe/Paris", -120], ["Asia/Kathmandu", -345], ["UTC", 0], [None, -540], [None, -540]]
