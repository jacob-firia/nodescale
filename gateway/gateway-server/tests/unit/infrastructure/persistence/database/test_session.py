# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for src/infrastructure/database (the engine and its sessions)."""

import contextlib
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.infrastructure.database import Base, get_db, get_engine, get_session_local, reset_database
from src.infrastructure.database import session as session_module


class TestDatabase:
    def test_get_engine_creates_engine(self) -> None:
        engine = get_engine()
        assert engine is not None

    def test_get_session_local_creates_sessionmaker(self) -> None:
        session_local = get_session_local()
        assert session_local is not None

    def test_get_db_yields_session(self) -> None:
        gen = get_db()
        session = next(gen)
        assert isinstance(session, Session)
        with contextlib.suppress(StopIteration):
            next(gen)

    def test_base_metadata_exists(self) -> None:
        assert Base.metadata is not None


@pytest.fixture
def in_memory_engine(monkeypatch: pytest.MonkeyPatch):
    """The engine get_engine builds for ``DB_URL=sqlite://``, as the e2e servers run."""
    monkeypatch.setattr(session_module, "get_settings", lambda: SimpleNamespace(DB_URL="sqlite://"))
    reset_database()
    yield get_engine()
    get_engine().dispose()
    reset_database()


def test_an_in_memory_database_is_one_database_for_every_thread(in_memory_engine) -> None:
    # FastAPI runs sync dependencies and handlers on worker threads, so every thread must
    # see the same database. A true in-memory SQLite database lives inside one connection,
    # which a connection per thread would leave empty for every other thread; the engine
    # keeps ``sqlite://`` on a throwaway file so every connection opens the same data.
    with in_memory_engine.begin() as conn:
        conn.execute(text("CREATE TABLE kept (x INTEGER)"))
        conn.execute(text("INSERT INTO kept VALUES (1)"))
    workers = 8
    turn, all_seen = threading.Lock(), threading.Barrier(workers)

    def rows_seen(_: int) -> int:
        with turn, in_memory_engine.connect() as conn:
            n = conn.execute(text("SELECT count(*) FROM kept")).scalar_one()
        all_seen.wait(timeout=10)  # every worker is a thread of its own, alive at once
        return n

    with ThreadPoolExecutor(workers) as pool:
        seen = list(pool.map(rows_seen, range(workers)))
    assert seen == [1] * workers
    with in_memory_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM kept")).scalar_one() == 1


def _request_session_on_a_worker() -> None:
    """What FastAPI does for a sync ``Depends(get_db)``: open, use and close on a worker thread."""
    gen = get_db()
    db = next(gen)
    db.execute(text("SELECT count(*) FROM kept")).scalar_one()
    gen.close()  # closes the session, which rolls back its transaction


def test_closing_a_request_session_keeps_another_sessions_pending_write(in_memory_engine) -> None:
    # The app's long-lived session writes on the event loop while a request's session closes
    # on a worker thread. Each session has a transaction of its own, so the request's
    # rollback leaves the other session's pending row alone.
    with in_memory_engine.begin() as conn:
        conn.execute(text("CREATE TABLE kept (x INTEGER)"))
    long_lived = get_session_local()()
    long_lived.execute(text("INSERT INTO kept VALUES (1)"))

    worker = threading.Thread(target=_request_session_on_a_worker)
    worker.start()
    worker.join()

    long_lived.commit()
    long_lived.close()
    with in_memory_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM kept")).scalar_one() == 1


def test_request_sessions_on_a_worker_and_writes_on_another_thread_do_not_collide(in_memory_engine) -> None:
    # A worker thread opens and closes request sessions in a loop while this thread writes
    # and commits. Every commit that returns keeps its row, and neither thread raises.
    with in_memory_engine.begin() as conn:
        conn.execute(text("CREATE TABLE kept (x INTEGER)"))
    go, stop = threading.Event(), threading.Event()
    errors: list[BaseException] = []

    def requests() -> None:
        go.wait()
        try:
            while not stop.is_set():
                _request_session_on_a_worker()
        except Exception as exc:  # noqa: BLE001  the test reports whatever the worker hit
            errors.append(exc)

    worker = threading.Thread(target=requests)
    worker.start()
    committed = 0
    session_local = get_session_local()
    go.set()
    try:
        for i in range(2000):
            if errors:
                break
            db = session_local()
            try:
                db.execute(text("INSERT INTO kept VALUES (:i)"), {"i": i})
                db.commit()
                committed += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                break
            finally:
                db.close()
    finally:
        stop.set()
        worker.join()

    assert not errors, f"{type(errors[0]).__name__}: {errors[0]}"
    with in_memory_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM kept")).scalar_one() == committed
