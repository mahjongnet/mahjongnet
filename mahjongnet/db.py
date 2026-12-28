"""The SQLite database.

Schema changes: raise SCHEMA_VERSION and add a function to MIGRATIONS that takes a connection from the version before to
the new one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

SCHEMA_VERSION = 4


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


MIGRATIONS: dict[int, Callable] = {2: _add_scores, 3: _add_signups, 4: _add_invites}


class Base(DeclarativeBase):
    pass


engine = create_engine(f"sqlite:///{settings.db}", connect_args={"timeout": 15})
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@event.listens_for(engine, "connect")
def _on_connect(connection, _record) -> None:
    for pragma in ("journal_mode=WAL", "foreign_keys=ON", "synchronous=NORMAL"):
        connection.execute(f"PRAGMA {pragma}")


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
    for step in range(version + 1, SCHEMA_VERSION + 1):
        with engine.begin() as conn:
            if not new:
                MIGRATIONS[step](conn)
            conn.exec_driver_sql(f"PRAGMA user_version={step}")


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    with SessionLocal() as db:
        yield db
