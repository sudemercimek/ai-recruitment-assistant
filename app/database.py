"""Shared SQLAlchemy engine and transaction-scoped sessions."""
from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.config import database_url


@lru_cache(maxsize=4)
def get_engine(url: str | None = None) -> Engine:
    """Return one engine per configured URL."""
    engine = create_engine(url or database_url(), pool_pre_ping=True)

    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


@contextmanager
def session_scope() -> Iterator[Session]:
    """Commit a successful operation and roll back any failed operation."""
    session = None
    try:
        session_factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
        session = session_factory()
        yield session
        session.commit()
    except OperationalError:
        if session is not None:
            session.rollback()
        raise DatabaseUnavailableError("The database is unavailable.") from None
    except Exception:
        if session is not None:
            session.rollback()
        raise
    finally:
        if session is not None:
            session.close()


class DatabaseUnavailableError(RuntimeError):
    """A safe message for connection failures without exposing the database URL."""
