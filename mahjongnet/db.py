"""The SQLite database.

Schema changes: raise SCHEMA_VERSION and add a function to MIGRATIONS that takes a connection from the version before to
the new one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings

SCHEMA_VERSION = 1
MIGRATIONS: dict[int, Callable] = {}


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
