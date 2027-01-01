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


def before_games_had_clubs(conn):
    """The layout of version 6."""
    conn.executescript("""PRAGMA foreign_keys=OFF; CREATE TABLE some AS SELECT * FROM tournaments; DROP TABLE tournaments; ALTER TABLE some RENAME TO tournaments; ALTER TABLE tournaments DROP COLUMN venue_id; DROP TABLE venues;
        ALTER TABLE users DROP COLUMN country; ALTER TABLE users DROP COLUMN province; ALTER TABLE users DROP COLUMN city; ALTER TABLE clubs DROP COLUMN country; ALTER TABLE clubs DROP COLUMN province; ALTER TABLE clubs DROP COLUMN city; ALTER TABLE tournaments DROP COLUMN finals; ALTER TABLE tournaments DROP COLUMN carry; ALTER TABLE rounds DROP COLUMN stage; ALTER TABLE tournaments DROP COLUMN second_chance; ALTER TABLE tournaments DROP COLUMN schedule; ALTER TABLE tournaments DROP COLUMN final_hands; ALTER TABLE tournaments DROP COLUMN final_minutes; ALTER TABLE rounds DROP COLUMN main_tables; DROP TABLE applications; ALTER TABLE clubs DROP COLUMN adding; ALTER TABLE clubs DROP COLUMN joining; ALTER TABLE clubs DROP COLUMN approving; DROP TABLE casual_games; DROP TABLE attendances; DROP TABLE night_guests; DROP TABLE game_nights; DROP TABLE night_series; DROP TABLE seasons; DROP TABLE comments; DROP TABLE reactions; ALTER TABLE clubs DROP COLUMN talk; DROP TABLE devices; ALTER TABLE users DROP COLUMN unwanted; DROP TABLE sign_ups; DROP TABLE partners; ALTER TABLE tournaments DROP COLUMN elsewhere; CREATE TABLE kept AS SELECT * FROM entries; DROP TABLE entries; ALTER TABLE kept RENAME TO entries; ALTER TABLE entries DROP COLUMN reminded_at; ALTER TABLE entries DROP COLUMN actor_id; ALTER TABLE roles DROP COLUMN since; DROP TABLE edits; DROP TABLE club_logos; ALTER TABLE clubs DROP COLUMN logo;
        ALTER TABLE clubs DROP COLUMN members_public; ALTER TABLE rounds DROP COLUMN clock_left; ALTER TABLE rounds DROP COLUMN clock_ends;
        DROP TABLE messages; DROP TABLE blocks; DROP TABLE user_avatars; DROP TABLE api_keys;
        DROP TABLE follows; DROP TABLE followers; DROP TABLE remote_results; DROP TABLE remote_actors; DROP TABLE shared; DROP TABLE deliveries; DROP TABLE blocked_servers;
        ALTER TABLE users DROP COLUMN followable; ALTER TABLE users DROP COLUMN hide_following; ALTER TABLE users DROP COLUMN hide_followers; ALTER TABLE users DROP COLUMN zone; ALTER TABLE flags DROP COLUMN call; ALTER TABLE flags DROP COLUMN coming;
        ALTER TABLE tournaments DROP COLUMN fee; ALTER TABLE tournaments DROP COLUMN plan; ALTER TABLE tournaments DROP COLUMN check_in; ALTER TABLE tournaments DROP COLUMN checking_in;
        ALTER TABLE entries DROP COLUMN came_at; ALTER TABLE entries DROP COLUMN paid_at; ALTER TABLE entries DROP COLUMN paid_to;
        ALTER TABLE users DROP COLUMN about; ALTER TABLE users DROP COLUMN link; ALTER TABLE users DROP COLUMN avatar;
        ALTER TABLE users DROP COLUMN mode; ALTER TABLE users DROP COLUMN color;
        DROP TABLE admin_notes; ALTER TABLE users DROP COLUMN suspended; ALTER TABLE users DROP COLUMN seen_at;
        ALTER TABLE casual_players DROP COLUMN bot; ALTER TABLE users DROP COLUMN bot; ALTER TABLE users DROP COLUMN language;
        CREATE TABLE casual_games (id INTEGER NOT NULL PRIMARY KEY, code VARCHAR NOT NULL UNIQUE, owner_id INTEGER NOT NULL REFERENCES users (id),
            ruleset VARCHAR NOT NULL, scoring JSON NOT NULL, created_at DATETIME NOT NULL, ended_at DATETIME, version INTEGER NOT NULL, stamp VARCHAR NOT NULL);
        INSERT INTO clubs (id, name, domain, local, ap_id, title, description, created_at) VALUES
            (7, 'a', 'y', 1, 'c7', 'A', '', '2026-12-28'), (8, 'b', 'y', 1, 'c8', 'B', '', '2026-12-28');""")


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


def test_invited_people_become_members(tmp_path):
    conn = start(tmp_path / "x.db")
    before_games_had_clubs(conn)
    user = "INSERT INTO users (id, username, domain, local, ap_id, display_name, session_version, is_admin, can_start_clubs, invited_by_id, created_at) VALUES "
    conn.execute(user + ", ".join(f"({n}, 'u{n}', 'y', 1, 'a{n}', '', 0, 0, {founder}, {by}, '2026-12-28')"
                                  for n, founder, by in ((1, 0, "NULL"), (2, 0, 1), (3, 1, 1), (4, 0, 1), (5, 0, "NULL"), (6, 0, 5))))
    conn.execute("INSERT INTO roles (club_id, user_id, role) VALUES (7, 1, 'organizer'), (7, 4, 'referee')")
    invite = "INSERT INTO invites (code, club_id, kind, uses, used, created_by_id, created_at, expires_at) VALUES "
    conn.execute(invite + ", ".join(f"('{n}', {club}, 'player', 9, {used}, {by}, '2026-12-28', '2026-12-29')"
                                    for n, (club, used, by) in enumerate(((7, 2, 1), (8, 0, 1), ("NULL", 1, 1), (7, 1, 5), (8, 1, 5)))))
    conn.execute("PRAGMA user_version=5")
    conn.commit()
    conn.close()
    found = start(tmp_path / "x.db").execute("SELECT club_id, user_id FROM roles WHERE role='member'").fetchall()
    assert found == [(7, 2)]                                         # for 6 it could be either club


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
    run = "import mahjongnet.db as d\ndef no(*a): raise OSError('disk full')\nd.copy = no\nd.init_db()"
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


def test_games_from_before_get_their_club(tmp_path):
    """If whoever opened them belongs to one."""
    conn = start(tmp_path / "x.db")
    before_games_had_clubs(conn)
    conn.executescript("""INSERT INTO roles (club_id, user_id, role) VALUES (7, 1, 'member'), (7, 2, 'member'), (8, 2, 'organizer');
        INSERT INTO casual_games (id, code, owner_id, ruleset, scoring, created_at, version, stamp)
            VALUES (1, 'a', 1, 'mcr', '{}', '2026-12-28', 0, ''), (2, 'b', 2, 'mcr', '{}', '2026-12-28', 0, ''), (3, 'c', 3, 'mcr', '{}', '2026-12-28', 0, '');
        PRAGMA user_version=6;""")
    conn.close()
    assert start(tmp_path / "x.db").execute("SELECT id, club_id FROM casual_games ORDER BY id").fetchall() == [(1, 7), (2, None), (3, None)]
