"""An older database becomes the same as a new one, and keeps what's in it."""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

RUN = "from mahjongnet.db import init_db; init_db(); init_db()"


def start(path):
    env = os.environ | {"MAHJONGNET_DB": str(path)}
    subprocess.run([sys.executable, "-c", RUN], env=env, check=True)
    return sqlite3.connect(path)


def layout(conn):
    tables = [name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return {name: ({(c[1], c[2], c[3], c[5]) for c in conn.execute(f"PRAGMA table_info({name})")},
                   {(f[2], f[3], f[4]) for f in conn.execute(f"PRAGMA foreign_key_list({name})")},
                   {(i[2], tuple(c[2] for c in conn.execute(f"PRAGMA index_info({i[1]})"))) for i in conn.execute(f"PRAGMA index_list({name})")})
            for name in tables}


def test_from_version_1(tmp_path):
    old = sqlite3.connect(tmp_path / "old.db")
    old.executescript(Path(__file__).with_name("schema1.sql").read_text())
    old.executescript("""
        INSERT INTO clubs (id, name, domain, local, ap_id, title, description, created_at) VALUES (1, 'x', 'y', 1, 'z', 'X', '', '2026-12-28');
        INSERT INTO tournaments (id, club_id, name, date, place, ruleset, rounds_planned, hands, seating, score_entry, scoring, ranking, created_at)
            VALUES (1, 1, 'T', '2026-12-28', '', 'zung-jung', 4, 8, 'random', 'table', '{}', '{}', '2026-12-28');
        INSERT INTO rounds (id, tournament_id, number, seating, started_at) VALUES (1, 1, 1, 'random', '2026-12-28'), (2, 1, 2, 'random', NULL);
        INSERT INTO entries (id, tournament_id, number, name, kind) VALUES (1, 1, 1, 'Budi', 'player'), (2, 1, 2, 'Sari', 'player');
        INSERT INTO seats (round_id, entry_id, "table", seat) VALUES (1, 1, 1, 0), (1, 2, 0, 0), (2, 1, 1, 0);
        PRAGMA user_version=1;""")
    old.close()
    upgraded, new = start(tmp_path / "old.db"), start(tmp_path / "new.db")
    assert layout(upgraded) == layout(new)
    assert upgraded.execute("PRAGMA user_version").fetchone() == new.execute("PRAGMA user_version").fetchone()
    assert upgraded.execute("SELECT round_id, number FROM game_tables").fetchall() == [(1, 1)]
    assert upgraded.execute("SELECT name FROM entries").fetchall() == [("Budi",), ("Sari",)]
    assert upgraded.execute("SELECT signup, places, time, about FROM tournaments").fetchall() == [("closed", None, "", "")]


def test_a_copy_is_made_first(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript(Path(__file__).with_name("schema1.sql").read_text())
    old.executescript("PRAGMA journal_mode=WAL; INSERT INTO key_values VALUES ('a', 'b'); PRAGMA user_version=1;")
    start(path).close()                                              # `old` is still open, so its change is only in the -wal file
    old.close()
    [copy] = tmp_path.glob("old.db.version-1.*.bak")
    with sqlite3.connect(copy) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (1,) and conn.execute("SELECT * FROM key_values").fetchall() == [("a", "b")]
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name='casual_games'").fetchall()
    start(path).close()
    start(tmp_path / "new.db").close()
    assert len(list(tmp_path.glob("*.bak*"))) == 1                   # only when something changes


def test_no_upgrade_without_a_copy(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as old:
        old.executescript(Path(__file__).with_name("schema1.sql").read_text() + "PRAGMA user_version=1;")
    run = "import sqlite3, mahjongnet.db as d\ndef no(*a): raise OSError('disk full')\nd.shutil.copymode = no\nd.init_db()"
    done = subprocess.run([sys.executable, "-c", run], env=os.environ | {"MAHJONGNET_DB": str(path)}, capture_output=True, text=True)
    assert done.returncode and "Nothing was changed" in done.stderr
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone() == (1,) and not list(tmp_path.glob("*.bak"))


def test_people_stay_logged_in(tmp_path):
    """Without a secret in the settings, one is made up and kept."""
    env = {key: value for key, value in os.environ.items() if key != "MAHJONGNET_SECRET"} | {"MAHJONGNET_DB": str(tmp_path / "x.db")}
    run = "import mahjongnet.app; from mahjongnet.config import settings; print(settings.secret)"
    first, second = (subprocess.run([sys.executable, "-c", run], env=env, check=True, capture_output=True, text=True).stdout.strip() for _ in range(2))
    assert first == second == (tmp_path / "x.secret").read_text() and len(first) == 64
    given = subprocess.run([sys.executable, "-c", run], env=env | {"MAHJONGNET_SECRET": "mine"}, check=True, capture_output=True, text=True).stdout.strip()
    assert given == "mine"
