# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Database engine and session management.

Provides lazy-initialized engine and session factory singletons,
plus the FastAPI dependency for request-scoped sessions.
"""

import atexit
import shutil
import tempfile
from typing import Any

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import sessionmaker

from src.infrastructure.config import get_settings

# Module-level singletons (lazy initialization)
_engine: Engine | None = None
_session_local: sessionmaker[Any] | None = None


def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """Configure SQLite performance PRAGMAs on each new connection.

    WAL mode enables concurrent readers with a single writer,
    and the other PRAGMAs reduce fsync overhead and use memory
    for temporary storage.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA temp_store=MEMORY")
    cursor.execute("PRAGMA mmap_size=268435456")
    cursor.close()


def get_engine() -> Engine:
    """Get database engine singleton.

    Creates engine on first call, reuses thereafter.
    Handles SQLite-specific configuration with thread safety.

    Returns:
        SQLAlchemy engine instance configured for database type.
    """
    global _engine
    if _engine is None:
        settings = get_settings()
        database_url = settings.DB_URL

        if "sqlite" in database_url:
            # An in-memory database (``sqlite://``, as the e2e servers run) lives inside one
            # connection, so sharing it means every session on every thread shares one
            # sqlite3 connection and its one transaction: a request's close on a worker
            # thread rolls back a write the event loop has not committed yet, and two
            # threads inside the connection at once corrupt its error state. Run it on a
            # throwaway file instead, so each session gets its own connection, as on a gateway.
            if make_url(database_url).database in (None, "", ":memory:"):
                folder = tempfile.mkdtemp(prefix="gateway-db-")
                atexit.register(shutil.rmtree, folder, ignore_errors=True)
                database_url = f"sqlite:///{folder}/gateway.db"
            _engine = create_engine(database_url, connect_args={"check_same_thread": False})
            event.listen(_engine, "connect", _set_sqlite_pragmas)
        else:
            _engine = create_engine(database_url)

    return _engine


def get_session_local() -> sessionmaker[Any]:
    """Get sessionmaker singleton.

    Returns:
        Session factory bound to database engine.
    """
    global _session_local
    if _session_local is None:
        _session_local = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())
    return _session_local


def get_db() -> Any:
    """FastAPI dependency for database sessions.

    Yields:
        Database session with automatic cleanup after request.
    """
    session_local = get_session_local()
    db = session_local()
    try:
        yield db
    finally:
        db.close()


def reset_database() -> None:
    """Reset database singletons (for testing)."""
    global _engine, _session_local
    _engine = None
    _session_local = None
