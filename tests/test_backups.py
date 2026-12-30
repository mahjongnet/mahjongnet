"""Copies of the database: made at night, downloaded by admins, and put back."""

import gzip
import io
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest

from conftest import PASSWORD
from mahjongnet import backups, ratelimit
from mahjongnet.config import settings
from test_admin import turn_on

SECRET = "blue whale 77"


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "backups", str(tmp_path / "copies"))
    monkeypatch.setattr(backups, "_problem", "")
    return tmp_path / "copies"


@pytest.fixture
def admin(browser):
    b = browser("boss")
    turn_on(b)
    return b


def names(path):
    with closing(sqlite3.connect(path)) as conn:
        return [name for name, in conn.execute("SELECT username FROM users ORDER BY id")]


def unpacked(data, tmp_path):
    path = tmp_path / "found.db"
    path.write_bytes(gzip.decompress(data))
    return names(path)


def test_nightly(browser, folder):
    browser("budi")
    backups.nightly(None)
    [copy] = backups.copies()
    assert copy.on == date.today() and unpacked(copy.path.read_bytes(), folder.parent) == ["budi"] and [p.name for p in folder.iterdir()] == [copy.path.name]
    at = copy.path.stat().st_mtime_ns
    backups.nightly(None)                                            # an hour later
    assert copy.path.stat().st_mtime_ns == at
    copy.path.rename(folder / f"mahjongnet-{date.today() - timedelta(days=3)}.db.gz")
    backups.nightly(None)                                            # the server was off
    assert len(backups.copies()) == 2


def test_which_are_kept():
    today, there = date(2027, 6, 15), set()
    for n in range(800):                                             # as it goes on, day after day
        there = backups.kept([*there, today + timedelta(days=n)])
    days, last = sorted(there, reverse=True), today + timedelta(days=799)
    assert days[:7] == [last - timedelta(days=n) for n in range(7)] and 18 <= len(days) <= 23
    assert 300 < (last - days[-1]).days < 370
    assert backups.kept([today]) == {today} and backups.kept([]) == set()


def test_only_admins_download(browser, admin):
    budi = browser("budi")
    for b in (budi, browser()):
        assert b.get("/admin/backups").status_code in (303, 403) and b.submit("/admin/backups", password=PASSWORD).status_code in (303, 403)
    admin.submit("/admin/off")
    assert admin.submit("/admin/backups", password=PASSWORD).status_code == 403


def test_download(admin, folder):
    assert "Nobody has downloaded a backup yet" in admin.get("/admin/overview").text
    wrong = admin.submit("/admin/backups", password="something else")
    assert wrong.status_code == 403 and "your password" in wrong.text and not list(folder.glob("*"))
    assert admin.submit("/admin/backups", password=PASSWORD, which="2001-01-01").status_code == 404
    assert admin.submit("/admin/backups", password=PASSWORD, which="../../x").status_code == 404
    answer = admin.submit("/admin/backups", password=PASSWORD)
    assert answer.status_code == 200 and ".db.gz" in answer.headers["content-disposition"] and "no-store" in answer.headers["cache-control"]
    assert unpacked(answer.content, folder.parent) == ["boss"] and not list(folder.iterdir())
    assert "downloaded a backup of everything" in admin.get("/admin/log").text and "Nobody has downloaded" not in admin.get("/admin/overview").text
    copy = backups.make()
    assert copy.on.isoformat() in admin.get("/admin/backups").text
    assert admin.submit("/admin/backups", password=PASSWORD, which=copy.on.isoformat()).content == copy.path.read_bytes()


def test_guessing_the_password_ends(admin):
    for _ in range(5):
        admin.submit("/admin/backups", password="something else")
    assert admin.submit("/admin/backups", password=PASSWORD).status_code == 429
    ratelimit.wrong_passwords_account.clear()


def test_locked(admin, folder):
    for lock, again in ((SECRET, "x"), ("", SECRET), ("short", "short")):
        assert admin.submit("/admin/backups", password=PASSWORD, lock=lock, again=again).status_code == 400
    answer = admin.submit("/admin/backups", password=PASSWORD, lock=SECRET, again=SECRET)
    assert answer.headers["content-disposition"].count(".db.gz.locked") and answer.content.startswith(backups.MAGIC) and not list(folder.iterdir())
    out = io.BytesIO()
    backups.unlock(io.BytesIO(answer.content), out, SECRET)
    assert unpacked(out.getvalue(), folder.parent) == ["boss"]


@pytest.mark.parametrize("size", [0, 1, 1000, 2000, 2001])
def test_locking(size, monkeypatch):
    monkeypatch.setattr(backups, "CHUNK", 1000)
    data, locked, out = os.urandom(size), io.BytesIO(), io.BytesIO()
    backups.lock(io.BytesIO(data), locked, SECRET)
    whole = locked.getvalue()
    backups.unlock(io.BytesIO(whole), out, SECRET)
    assert out.getvalue() == data
    first = len(backups.MAGIC) + 16
    broken = [whole[:-1], whole[:-1] + bytes([whole[-1] ^ 1]), whole[:first], whole + b"x"]
    if size > 1000:                                                  # cut off after a piece, or without the first
        broken += [whole[:first + 4 + 1016], whole[:first] + whole[first + 4 + 1016:]]
    for bad, password in [*((b, SECRET) for b in broken), (whole, "another one")]:
        with pytest.raises(backups.BackupError):
            backups.unlock(io.BytesIO(bad), io.BytesIO(), password)


def test_when_it_fails(admin, monkeypatch, folder):
    def full(*_):
        raise OSError("No space left on device")
    monkeypatch.setattr(backups.database, "copy", full)
    with pytest.raises(backups.BackupError):
        backups.nightly(None)
    assert "No space left on device" in admin.get("/admin/overview").text
    answer = admin.submit("/admin/backups", password=PASSWORD)
    assert answer.status_code == 500 and "disk is full" in answer.text and not list(folder.iterdir())


def run(tmp_path, *words, answer="yes\n"):
    env = os.environ | {"MAHJONGNET_DB": str(tmp_path / "site.db"), "MAHJONGNET_BACKUPS": str(tmp_path / "copies"), "MAHJONGNET_PORT": "1", "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, "-m", "mahjongnet", *words], env=env, input=answer, capture_output=True, text=True)


def test_putting_one_back(browser, tmp_path):
    browser("budi")
    copy = backups.make().path
    browser("sari")
    site = tmp_path / "site.db"
    backups.database.copy(Path(settings.db), site)
    assert names(site) == ["budi", "sari"]
    assert "Nothing was changed" in run(tmp_path, "restore", str(copy), answer="no\n").stderr and names(site) == ["budi", "sari"]
    done = run(tmp_path, "restore", str(copy))
    assert done.returncode == 0 and "1 people" in done.stdout, done.stderr
    [old] = tmp_path.glob("site.db.before-restore.*.bak")
    assert names(site) == ["budi"] and names(old) == ["budi", "sari"] and not list(tmp_path.glob("*.restoring*"))
    assert run(tmp_path, "backup").returncode == 0
    site.unlink()
    assert run(tmp_path, "restore", str(old)).returncode == 0 and names(site) == ["budi", "sari"]                   # one that isn't compressed, after everything was lost


def test_what_is_not_a_backup(tmp_path):
    site, strange, empty, newer = (tmp_path / name for name in ("site.db", "strange", "empty.db", "newer.db"))
    site.write_bytes(b"as it was")
    strange.write_bytes(b"hello")
    sqlite3.connect(empty).executescript("CREATE TABLE x (y); PRAGMA user_version=3;")
    sqlite3.connect(newer).executescript("CREATE TABLE users (y); CREATE TABLE clubs (y); CREATE TABLE tournaments (y); PRAGMA user_version=9999;")
    cut = tmp_path / "cut.gz"
    cut.write_bytes(gzip.compress(os.urandom(5000))[:3000])
    for path, why in ((strange, "isn't a database"), (empty, "isn't a database of MahjongNet"), (newer, "newer version"), (cut, "can't be read"), (tmp_path / "none", "no file")):
        done = run(tmp_path, "restore", str(path))
        assert done.returncode and why in done.stderr, (path, done.stderr)
    assert site.read_bytes() == b"as it was" and not list(tmp_path.glob("*.restoring*"))


def test_not_while_the_server_runs(tmp_path):
    import socket
    with socket.create_server(("127.0.0.1", 0)) as server:
        env = os.environ | {"MAHJONGNET_DB": str(tmp_path / "site.db"), "MAHJONGNET_PORT": str(server.getsockname()[1])}
        (tmp_path / "x").write_bytes(b"x")
        done = subprocess.run([sys.executable, "-m", "mahjongnet", "restore", str(tmp_path / "x")], env=env, capture_output=True, text=True)
    assert done.returncode and "still running" in done.stderr
