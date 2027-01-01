"""The SQLite database.

Schema changes: raise SCHEMA_VERSION and add a function to MIGRATIONS that takes a connection from the version before to
the new one.
"""

from __future__ import annotations

import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

SCHEMA_VERSION = 36
log = logging.getLogger("uvicorn.error")


def _add_scores(conn) -> None:
    for sql in (
        "ALTER TABLE rounds ADD COLUMN closed_at DATETIME",
        "ALTER TABLE tournaments ADD COLUMN finished_at DATETIME",
        "ALTER TABLE tournaments ADD COLUMN stamp VARCHAR NOT NULL DEFAULT ''",
        """CREATE TABLE table_codes (
            id INTEGER NOT NULL PRIMARY KEY, tournament_id INTEGER NOT NULL REFERENCES tournaments (id), number INTEGER NOT NULL,
            code VARCHAR NOT NULL UNIQUE, UNIQUE (tournament_id, number))""",
        """CREATE TABLE game_tables (
            id INTEGER NOT NULL PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES rounds (id), number INTEGER NOT NULL,
            scorer_id INTEGER REFERENCES entries (id), scorer_key VARCHAR, done_at DATETIME, version INTEGER NOT NULL,
            UNIQUE (round_id, number))""",
        """CREATE TABLE hands (
            id INTEGER NOT NULL PRIMARY KEY, table_id INTEGER NOT NULL REFERENCES game_tables (id), client_id VARCHAR NOT NULL,
            result JSON NOT NULL, value INTEGER NOT NULL, changes JSON NOT NULL, revision INTEGER NOT NULL, removed BOOLEAN NOT NULL,
            created_at DATETIME NOT NULL, created_by VARCHAR NOT NULL, UNIQUE (table_id, client_id))""",
        """CREATE TABLE hand_changes (
            id INTEGER NOT NULL PRIMARY KEY, hand_id INTEGER NOT NULL REFERENCES hands (id), at DATETIME NOT NULL, who VARCHAR NOT NULL,
            before JSON NOT NULL, after JSON)""",
        "CREATE INDEX ix_hand_changes_hand_id ON hand_changes (hand_id)",
        """CREATE TABLE flags (
            id INTEGER NOT NULL PRIMARY KEY, table_id INTEGER NOT NULL REFERENCES game_tables (id), hand_id INTEGER REFERENCES hands (id),
            note VARCHAR NOT NULL, at DATETIME NOT NULL, resolved_by VARCHAR NOT NULL)""",
        "CREATE INDEX ix_flags_table_id ON flags (table_id)",
        """CREATE TABLE penalties (
            id INTEGER NOT NULL PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES rounds (id), entry_id INTEGER NOT NULL REFERENCES entries (id),
            points INTEGER NOT NULL, off VARCHAR NOT NULL, reason VARCHAR NOT NULL, at DATETIME NOT NULL, who VARCHAR NOT NULL,
            removed_by VARCHAR NOT NULL)""",
        "CREATE INDEX ix_penalties_round_id ON penalties (round_id)",
        """INSERT INTO game_tables (round_id, number, version) SELECT DISTINCT seats.round_id, seats."table", 0 FROM seats
            JOIN rounds ON rounds.id = seats.round_id WHERE rounds.started_at IS NOT NULL AND seats."table" > 0""",
    ):
        conn.exec_driver_sql(sql)


def _add_signups(conn) -> None:
    for sql in (
        "ALTER TABLE tournaments ADD COLUMN time VARCHAR NOT NULL DEFAULT ''",
        "ALTER TABLE tournaments ADD COLUMN about TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE tournaments ADD COLUMN signup VARCHAR NOT NULL DEFAULT 'closed'",
        "ALTER TABLE tournaments ADD COLUMN places INTEGER",
        "ALTER TABLE entries ADD COLUMN user_id INTEGER REFERENCES users (id)",
        "CREATE INDEX ix_entries_user_id ON entries (user_id)",
        "CREATE UNIQUE INDEX one_entry_each ON entries (tournament_id, user_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_invites(conn) -> None:
    for sql in (
        "ALTER TABLE users ADD COLUMN can_start_clubs BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN invited_by_id INTEGER REFERENCES users (id)",
        """CREATE TABLE invites (
            id INTEGER NOT NULL PRIMARY KEY, code VARCHAR NOT NULL UNIQUE, club_id INTEGER REFERENCES clubs (id), kind VARCHAR NOT NULL,
            uses INTEGER NOT NULL, used INTEGER NOT NULL, created_by_id INTEGER NOT NULL REFERENCES users (id),
            created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL)""",
        "CREATE INDEX ix_invites_club_id ON invites (club_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_casual(conn) -> None:
    for sql in (
        """CREATE TABLE casual_games (
            id INTEGER NOT NULL PRIMARY KEY, code VARCHAR NOT NULL UNIQUE, owner_id INTEGER NOT NULL REFERENCES users (id),
            ruleset VARCHAR NOT NULL, scoring JSON NOT NULL, created_at DATETIME NOT NULL, ended_at DATETIME, version INTEGER NOT NULL,
            stamp VARCHAR NOT NULL)""",
        "CREATE INDEX ix_casual_games_owner_id ON casual_games (owner_id)",
        """CREATE TABLE casual_players (
            id INTEGER NOT NULL PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES casual_games (id), user_id INTEGER REFERENCES users (id),
            name VARCHAR NOT NULL, seat INTEGER, UNIQUE (game_id, user_id))""",
        "CREATE INDEX ix_casual_players_user_id ON casual_players (user_id)",
        """CREATE TABLE casual_hands (
            id INTEGER NOT NULL PRIMARY KEY, game_id INTEGER NOT NULL REFERENCES casual_games (id), client_id VARCHAR NOT NULL,
            seats JSON NOT NULL, result JSON NOT NULL, value INTEGER NOT NULL, changes JSON NOT NULL, revision INTEGER NOT NULL,
            removed BOOLEAN NOT NULL, created_at DATETIME NOT NULL, history JSON NOT NULL, UNIQUE (game_id, client_id))""",
    ):
        conn.exec_driver_sql(sql)


def _add_members(conn) -> None:
    """People who came with a club's invitation belong to it now. Which one it was is only known if whoever sent it did so for one club."""
    conn.exec_driver_sql("""INSERT INTO roles (club_id, user_id, role)
        SELECT MIN(invites.club_id), users.id, 'member' FROM users
            JOIN invites ON invites.created_by_id = users.invited_by_id AND invites.club_id IS NOT NULL AND invites.used > 0
        WHERE NOT users.can_start_clubs AND users.id NOT IN (SELECT user_id FROM roles)
        GROUP BY users.id HAVING COUNT(DISTINCT invites.club_id) = 1""")


def _add_club_of_games(conn) -> None:
    """Whoever opened a casual game chooses its club. For those from before it's only known if they belong to one club."""
    for sql in (
        "ALTER TABLE casual_games ADD COLUMN club_id INTEGER REFERENCES clubs (id)",
        "CREATE INDEX ix_casual_games_club_id ON casual_games (club_id)",
        """UPDATE casual_games SET club_id = (SELECT MIN(club_id) FROM roles WHERE user_id = casual_games.owner_id)
            WHERE (SELECT COUNT(*) FROM roles WHERE user_id = casual_games.owner_id) = 1""",
    ):
        conn.exec_driver_sql(sql)


def _add_swaps(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE casual_games ADD COLUMN swaps JSON NOT NULL DEFAULT '[]'")


def _add_logos(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE clubs ADD COLUMN logo VARCHAR NOT NULL DEFAULT ''")
    conn.exec_driver_sql("CREATE TABLE club_logos (club_id INTEGER NOT NULL PRIMARY KEY REFERENCES clubs (id), data BLOB NOT NULL)")


def _add_profiles(conn) -> None:
    for sql in (
        "ALTER TABLE users ADD COLUMN about TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE users ADD COLUMN link VARCHAR NOT NULL DEFAULT ''",
        "ALTER TABLE users ADD COLUMN avatar VARCHAR NOT NULL DEFAULT ''",
        "CREATE TABLE user_avatars (user_id INTEGER NOT NULL PRIMARY KEY REFERENCES users (id), data BLOB NOT NULL)",
        """CREATE TABLE messages (
            id INTEGER NOT NULL PRIMARY KEY, sender_id INTEGER NOT NULL REFERENCES users (id), to_id INTEGER NOT NULL REFERENCES users (id),
            text TEXT NOT NULL, at DATETIME NOT NULL, read_at DATETIME, club VARCHAR NOT NULL)""",
        "CREATE INDEX ix_messages_sender_id ON messages (sender_id)",
        "CREATE INDEX ix_messages_to_id ON messages (to_id)",
        "CREATE INDEX ix_messages_club ON messages (club)",
        """CREATE TABLE blocks (
            user_id INTEGER NOT NULL REFERENCES users (id), blocked_id INTEGER NOT NULL REFERENCES users (id), PRIMARY KEY (user_id, blocked_id))""",
    ):
        conn.exec_driver_sql(sql)


def _add_edits(conn) -> None:
    for sql in (
        """CREATE TABLE edits (
            id INTEGER NOT NULL PRIMARY KEY, tournament_id INTEGER REFERENCES tournaments (id), game_id INTEGER REFERENCES casual_games (id),
            round INTEGER, "table" INTEGER, at DATETIME NOT NULL, who VARCHAR NOT NULL, what VARCHAR NOT NULL, data JSON NOT NULL)""",
        "CREATE INDEX ix_edits_tournament_id ON edits (tournament_id)",
        "CREATE INDEX ix_edits_game_id ON edits (game_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_length(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE casual_games ADD COLUMN length INTEGER")


def _add_colors(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE users ADD COLUMN mode VARCHAR NOT NULL DEFAULT ''")
    conn.exec_driver_sql("ALTER TABLE users ADD COLUMN color VARCHAR NOT NULL DEFAULT ''")


def _add_admin(conn) -> None:
    for sql in (
        "ALTER TABLE users ADD COLUMN suspended BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE users ADD COLUMN seen_at DATETIME",
        "CREATE TABLE admin_notes (id INTEGER NOT NULL PRIMARY KEY, at DATETIME NOT NULL, who VARCHAR NOT NULL, what VARCHAR NOT NULL, about VARCHAR NOT NULL, data JSON NOT NULL)",
    ):
        conn.exec_driver_sql(sql)


def _add_public_members(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE clubs ADD COLUMN members_public BOOLEAN NOT NULL DEFAULT 0")


def _add_clock(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE rounds ADD COLUMN clock_left INTEGER")
    conn.exec_driver_sql("ALTER TABLE rounds ADD COLUMN clock_ends DATETIME")


def _add_api_keys(conn) -> None:
    conn.exec_driver_sql("""CREATE TABLE api_keys (
        id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), name VARCHAR NOT NULL, may_write BOOLEAN NOT NULL, hash VARCHAR NOT NULL UNIQUE,
        session_version INTEGER NOT NULL, created_at DATETIME NOT NULL, used_at DATETIME)""")
    conn.exec_driver_sql("CREATE INDEX ix_api_keys_user_id ON api_keys (user_id)")


def _add_following(conn) -> None:
    for sql in (
        "ALTER TABLE users ADD COLUMN followable BOOLEAN NOT NULL DEFAULT 1",
        """CREATE TABLE remote_actors (
            id INTEGER NOT NULL PRIMARY KEY, ap_id VARCHAR NOT NULL UNIQUE, kind VARCHAR NOT NULL, name VARCHAR NOT NULL, domain VARCHAR NOT NULL, title VARCHAR NOT NULL,
            about TEXT NOT NULL, url VARCHAR NOT NULL, inbox VARCHAR NOT NULL, shared_inbox VARCHAR NOT NULL, outbox VARCHAR NOT NULL, public_key_pem TEXT NOT NULL,
            shares BOOLEAN NOT NULL, fetched_at DATETIME NOT NULL, looked_at DATETIME)""",
        "CREATE INDEX ix_remote_actors_domain ON remote_actors (domain)",
        """CREATE TABLE follows (
            id INTEGER NOT NULL PRIMARY KEY, follower_id INTEGER NOT NULL REFERENCES users (id), actor_id INTEGER REFERENCES remote_actors (id), user_id INTEGER REFERENCES users (id),
            club_id INTEGER REFERENCES clubs (id), code VARCHAR NOT NULL UNIQUE, state VARCHAR NOT NULL, created_at DATETIME NOT NULL,
            UNIQUE (follower_id, actor_id), UNIQUE (follower_id, user_id), UNIQUE (follower_id, club_id))""",
        """CREATE TABLE followers (
            id INTEGER NOT NULL PRIMARY KEY, actor_id INTEGER NOT NULL REFERENCES remote_actors (id), user_id INTEGER REFERENCES users (id), club_id INTEGER REFERENCES clubs (id),
            code VARCHAR NOT NULL, created_at DATETIME NOT NULL, UNIQUE (actor_id, user_id), UNIQUE (actor_id, club_id))""",
        """CREATE TABLE remote_results (
            id INTEGER NOT NULL PRIMARY KEY, ap_id VARCHAR NOT NULL UNIQUE, actor_id INTEGER NOT NULL REFERENCES remote_actors (id), at DATETIME NOT NULL, url VARCHAR NOT NULL, data JSON NOT NULL)""",
        """CREATE TABLE shared (
            id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER REFERENCES users (id), club_id INTEGER REFERENCES clubs (id), "key" VARCHAR NOT NULL, digest VARCHAR NOT NULL, stamp VARCHAR NOT NULL,
            created_at DATETIME NOT NULL, UNIQUE (user_id, "key"), UNIQUE (club_id, "key"))""",
        """CREATE TABLE deliveries (
            id INTEGER NOT NULL PRIMARY KEY, inbox VARCHAR NOT NULL, signer VARCHAR NOT NULL, "key" TEXT NOT NULL, payload TEXT NOT NULL, attempts INTEGER NOT NULL, error VARCHAR NOT NULL,
            failed BOOLEAN NOT NULL, created_at DATETIME NOT NULL, next_at DATETIME NOT NULL)""",
        "CREATE TABLE blocked_servers (domain VARCHAR NOT NULL PRIMARY KEY, why VARCHAR NOT NULL, created_at DATETIME NOT NULL)",
        *(f"CREATE INDEX ix_{table}_{column} ON {table} ({column})" for table, column in (
            ("follows", "actor_id"), ("follows", "user_id"), ("follows", "club_id"), ("followers", "user_id"), ("followers", "club_id"), ("remote_results", "actor_id"), ("deliveries", "inbox"))),
    ):
        conn.exec_driver_sql(sql)


def _add_arrivals(conn) -> None:
    for sql in (
        "ALTER TABLE tournaments ADD COLUMN fee VARCHAR NOT NULL DEFAULT ''",
        "ALTER TABLE tournaments ADD COLUMN check_in VARCHAR NOT NULL DEFAULT ''",
        "ALTER TABLE tournaments ADD COLUMN checking_in BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE entries ADD COLUMN came_at DATETIME",
        "ALTER TABLE entries ADD COLUMN paid_at DATETIME",
        "ALTER TABLE entries ADD COLUMN paid_to VARCHAR NOT NULL DEFAULT ''",
        "ALTER TABLE flags ADD COLUMN call BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE flags ADD COLUMN coming VARCHAR NOT NULL DEFAULT ''",
    ):
        conn.exec_driver_sql(sql)


def _add_timetable(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE tournaments ADD COLUMN plan JSON")


def _add_nights(conn) -> None:
    for sql in (
        "CREATE TABLE game_nights (id INTEGER NOT NULL PRIMARY KEY, club_id INTEGER NOT NULL REFERENCES clubs (id), created_by_id INTEGER REFERENCES users (id), "
        "title VARCHAR NOT NULL, date VARCHAR NOT NULL, time VARCHAR NOT NULL, until VARCHAR NOT NULL, place VARCHAR NOT NULL, about TEXT NOT NULL, "
        "cancelled BOOLEAN NOT NULL, created_at DATETIME NOT NULL)",
        "CREATE INDEX ix_game_nights_club_id ON game_nights (club_id)",
        "CREATE TABLE attendances (night_id INTEGER NOT NULL REFERENCES game_nights (id), user_id INTEGER NOT NULL REFERENCES users (id), at DATETIME NOT NULL, "
        "PRIMARY KEY (night_id, user_id))",
        "CREATE INDEX ix_attendances_user_id ON attendances (user_id)",
        "ALTER TABLE roles ADD COLUMN since DATETIME",               # nobody knows it of those from before
    ):
        conn.exec_driver_sql(sql)


def _add_joining(conn) -> None:
    for sql in (
        "ALTER TABLE clubs ADD COLUMN adding VARCHAR NOT NULL DEFAULT 'members'",                # as it was before there was a choice
        "ALTER TABLE clubs ADD COLUMN joining VARCHAR NOT NULL DEFAULT 'added'",
        "ALTER TABLE clubs ADD COLUMN approving VARCHAR NOT NULL DEFAULT 'organizers'",
        "CREATE TABLE applications (club_id INTEGER NOT NULL REFERENCES clubs (id), user_id INTEGER NOT NULL REFERENCES users (id), text TEXT NOT NULL, at DATETIME NOT NULL, "
        "PRIMARY KEY (club_id, user_id))",
        "CREATE INDEX ix_applications_user_id ON applications (user_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_finals(conn) -> None:
    for sql in ("ALTER TABLE tournaments ADD COLUMN finals VARCHAR NOT NULL DEFAULT 'none'", "ALTER TABLE tournaments ADD COLUMN carry VARCHAR NOT NULL DEFAULT 'zero'",
                "ALTER TABLE rounds ADD COLUMN stage VARCHAR NOT NULL DEFAULT ''"):
        conn.exec_driver_sql(sql)


def _add_company(conn) -> None:
    things = "tournament_id INTEGER REFERENCES tournaments (id), game_id INTEGER REFERENCES casual_games (id), night_id INTEGER REFERENCES game_nights (id)"
    for sql in (
        "CREATE TABLE night_series (id INTEGER NOT NULL PRIMARY KEY, club_id INTEGER NOT NULL REFERENCES clubs (id), every VARCHAR NOT NULL, nth INTEGER NOT NULL, "
        "last_date VARCHAR NOT NULL, ends VARCHAR NOT NULL, details JSON NOT NULL)",
        "CREATE INDEX ix_night_series_club_id ON night_series (club_id)",
        "CREATE TABLE seasons (id INTEGER NOT NULL PRIMARY KEY, club_id INTEGER NOT NULL REFERENCES clubs (id), name VARCHAR NOT NULL, starts VARCHAR NOT NULL, "
        "ends VARCHAR NOT NULL, counts VARCHAR NOT NULL, least INTEGER NOT NULL)",
        "CREATE INDEX ix_seasons_club_id ON seasons (club_id)",
        "ALTER TABLE clubs ADD COLUMN talk BOOLEAN NOT NULL DEFAULT 1",
        f"CREATE TABLE comments (id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), {things}, text TEXT NOT NULL, at DATETIME NOT NULL)",
        f"CREATE TABLE reactions (id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), {things}, kind VARCHAR NOT NULL, "
        "UNIQUE (user_id, tournament_id, kind), UNIQUE (user_id, game_id, kind), UNIQUE (user_id, night_id, kind))",
        *(f"CREATE INDEX ix_{table}_{column} ON {table} ({column})" for table in ("comments", "reactions") for column in ("tournament_id", "game_id", "night_id")),
        "ALTER TABLE entries ADD COLUMN actor_id INTEGER REFERENCES remote_actors (id)",
        "CREATE INDEX ix_entries_actor_id ON entries (actor_id)",
        "ALTER TABLE tournaments ADD COLUMN elsewhere VARCHAR NOT NULL DEFAULT 'no'",
        "CREATE TABLE sign_ups (id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), actor_id INTEGER NOT NULL REFERENCES remote_actors (id), "
        "ap_id VARCHAR NOT NULL, code VARCHAR NOT NULL UNIQUE, state VARCHAR NOT NULL, name VARCHAR NOT NULL, date VARCHAR NOT NULL, time VARCHAR NOT NULL, place VARCHAR NOT NULL, "
        "finished BOOLEAN NOT NULL, rank INTEGER, of INTEGER NOT NULL, round_number INTEGER, table_number INTEGER, reminded_at DATETIME, looked_at DATETIME NOT NULL, created_at DATETIME NOT NULL, UNIQUE (user_id, ap_id))",
        "CREATE INDEX ix_sign_ups_actor_id ON sign_ups (actor_id)",
        "CREATE TABLE partners (domain VARCHAR NOT NULL PRIMARY KEY, title VARCHAR NOT NULL, data JSON, error VARCHAR NOT NULL, fetched_at DATETIME, asked_at DATETIME, created_at DATETIME NOT NULL)",
        "CREATE TABLE devices (id INTEGER NOT NULL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users (id), address VARCHAR NOT NULL UNIQUE, key VARCHAR NOT NULL, "
        "auth VARCHAR NOT NULL, language VARCHAR NOT NULL, offset INTEGER NOT NULL, session_version INTEGER NOT NULL, created_at DATETIME NOT NULL)",
        "CREATE INDEX ix_devices_user_id ON devices (user_id)",
        "ALTER TABLE users ADD COLUMN unwanted JSON",
        "ALTER TABLE attendances ADD COLUMN reminded_at DATETIME",
        "ALTER TABLE entries ADD COLUMN reminded_at DATETIME",
        "ALTER TABLE game_nights ADD COLUMN series_id INTEGER REFERENCES night_series (id)",
        "CREATE INDEX ix_game_nights_series_id ON game_nights (series_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_zones(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE users ADD COLUMN zone VARCHAR NOT NULL DEFAULT ''")


def _add_venues(conn) -> None:
    conn.exec_driver_sql("CREATE TABLE venues (id INTEGER NOT NULL PRIMARY KEY, name VARCHAR NOT NULL, country VARCHAR NOT NULL, province VARCHAR NOT NULL, city VARCHAR NOT NULL, "
                         "address VARCHAR NOT NULL, lat DOUBLE, lon DOUBLE, hours TEXT NOT NULL, fee VARCHAR NOT NULL, fee_per VARCHAR NOT NULL, about TEXT NOT NULL, link VARCHAR NOT NULL, club_id INTEGER REFERENCES clubs (id), "
                         "owner_id INTEGER REFERENCES users (id), created_by_id INTEGER REFERENCES users (id), created_at DATETIME NOT NULL)")
    conn.exec_driver_sql("CREATE INDEX ix_venues_club_id ON venues (club_id)")
    conn.exec_driver_sql("CREATE INDEX ix_venues_owner_id ON venues (owner_id)")
    for table in ("tournaments", "game_nights", "casual_games"):
        conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN venue_id INTEGER REFERENCES venues (id)")
        conn.exec_driver_sql(f"CREATE INDEX ix_{table}_venue_id ON {table} (venue_id)")
    for table in ("users", "clubs"):
        for level in ("country", "province", "city"):
            conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {level} VARCHAR NOT NULL DEFAULT ''")


def _add_knockout(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE tournaments ADD COLUMN second_chance VARCHAR NOT NULL DEFAULT 'yes'")
    conn.exec_driver_sql("ALTER TABLE rounds ADD COLUMN main_tables INTEGER NOT NULL DEFAULT 0")


def _add_schedule(conn) -> None:
    for sql in ("schedule JSON", "final_hands INTEGER", "final_minutes INTEGER"):
        conn.exec_driver_sql(f"ALTER TABLE tournaments ADD COLUMN {sql}")


def _add_hidden_follows(conn) -> None:
    for column in ("hide_following", "hide_followers"):
        conn.exec_driver_sql(f"ALTER TABLE users ADD COLUMN {column} BOOLEAN NOT NULL DEFAULT 0")


def _add_deleted_messages(conn) -> None:
    for column in ("sender_deleted", "to_deleted"):
        conn.exec_driver_sql(f"ALTER TABLE messages ADD COLUMN {column} BOOLEAN NOT NULL DEFAULT 0")


def _add_endings(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE casual_games ADD COLUMN endings JSON NOT NULL DEFAULT '[]'")


def _add_invited_clubs(conn) -> None:
    for sql in (
        "CREATE TABLE night_guests (night_id INTEGER NOT NULL REFERENCES game_nights (id), club_id INTEGER NOT NULL REFERENCES clubs (id), accepted BOOLEAN NOT NULL, PRIMARY KEY (night_id, club_id))",
        "CREATE INDEX ix_night_guests_club_id ON night_guests (club_id)",
        "ALTER TABLE night_series ADD COLUMN guests JSON NOT NULL DEFAULT '{}'",
        "ALTER TABLE casual_games ADD COLUMN night_id INTEGER REFERENCES game_nights (id)",
        "CREATE INDEX ix_casual_games_night_id ON casual_games (night_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_bots(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE casual_players ADD COLUMN bot BOOLEAN NOT NULL DEFAULT 0")


def _add_bot_accounts(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE users ADD COLUMN bot BOOLEAN NOT NULL DEFAULT 0")


def _add_keys_for_games(conn) -> None:
    for sql in (
        "ALTER TABLE api_keys ADD COLUMN games_only BOOLEAN NOT NULL DEFAULT 0",
        "ALTER TABLE casual_games ADD COLUMN key_id INTEGER REFERENCES api_keys (id) ON DELETE SET NULL",
        "CREATE INDEX ix_casual_games_key_id ON casual_games (key_id)",
    ):
        conn.exec_driver_sql(sql)


def _add_languages(conn) -> None:
    conn.exec_driver_sql("ALTER TABLE users ADD COLUMN language VARCHAR NOT NULL DEFAULT ''")


MIGRATIONS: dict[int, Callable] = {2: _add_scores, 3: _add_signups, 4: _add_invites, 5: _add_casual, 6: _add_members, 7: _add_club_of_games,
                                    8: _add_swaps, 9: _add_logos, 10: _add_profiles, 11: _add_edits, 12: _add_length, 13: _add_colors, 14: _add_admin,
                                    15: _add_public_members, 16: _add_clock, 17: _add_api_keys, 18: _add_following, 19: _add_arrivals, 20: _add_timetable, 21: _add_nights, 22: _add_joining, 23: _add_finals,
                                    24: _add_company, 25: _add_zones, 26: _add_venues, 27: _add_knockout, 28: _add_schedule, 29: _add_hidden_follows, 30: _add_deleted_messages, 31: _add_endings,
                                    32: _add_invited_clubs, 33: _add_bots, 34: _add_bot_accounts, 35: _add_keys_for_games, 36: _add_languages}


class Base(DeclarativeBase):
    pass


# No limit on connections: with one, requests that wait for a connection keep those that have one from finishing, and everything stands still.
engine = create_engine(f"sqlite:///{settings.db}", connect_args={"timeout": 15}, max_overflow=-1)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _on_connect(connection, _record) -> None:
    for pragma in ("journal_mode=WAL", "foreign_keys=ON", "synchronous=NORMAL"):
        connection.execute(f"PRAGMA {pragma}")


def copy(source: Path, path: Path) -> None:
    """A checked copy of a database, also while it's in use. Only the server can read it: it has everyone's password hashes."""
    part = path.with_name(path.name + ".part")
    try:
        part.unlink(missing_ok=True)
        os.close(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        with closing(sqlite3.connect(source, timeout=15)) as old, closing(sqlite3.connect(part)) as new:
            old.backup(new)                                          # also what's still in the -wal file
            new.execute("PRAGMA journal_mode=DELETE")
            if new.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("the copy is damaged")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def _back_up(version: int) -> Path:
    """A copy of the database beside it, before an upgrade changes it. Without one there's no upgrade."""
    source = Path(settings.db)
    path = source.with_name(f"{source.name}.version-{version}.{datetime.now():%Y-%m-%d-%H%M%S}.bak")
    try:
        copy(source, path)
    except (OSError, sqlite3.Error) as e:
        raise SystemExit(f"mahjongnet: the database has to be upgraded, but can't be backed up to {path}: {e}. Nothing was changed.") from None
    log.warning("The database is being upgraded from version %s to %s. A copy of the old one is in %s", version, SCHEMA_VERSION, path)
    return path


def init_db() -> None:
    from . import models  # noqa: F401  (register the tables)

    with engine.connect() as conn:
        version = conn.exec_driver_sql("PRAGMA user_version").scalar() or 0
        new = not inspect(conn).get_table_names()
    if version > SCHEMA_VERSION:
        raise SystemExit("mahjongnet: this database was used by a newer version of mahjongnet. Upgrade mahjongnet.")
    if new:
        Base.metadata.create_all(engine)
        version = SCHEMA_VERSION - 1
    elif version < SCHEMA_VERSION:
        _back_up(version)
    for step in range(version + 1, SCHEMA_VERSION + 1):
        with engine.begin() as conn:
            if not new:
                MIGRATIONS[step](conn)
            conn.exec_driver_sql(f"PRAGMA user_version={step}")


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with SessionLocal() as db:
        yield db
