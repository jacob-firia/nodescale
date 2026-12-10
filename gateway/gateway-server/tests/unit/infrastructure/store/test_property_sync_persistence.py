# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The per-property sync table's write-behind branch, against a real database.

These run on an in-memory SQLite rather than mocks because the claims worth
making here are about the schema and the commit profile — that the DDL accepts
what the record holds, that a snapshot survives a round trip unchanged, and
that writing forty properties costs one commit rather than forty. A mocked
session can be made to agree with any of those without them being true.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from src.core.devices.records import (
    NodeConfig,
    PropertySyncEntry,
    PropertySyncSnapshot,
)
from src.infrastructure.database import Base, register_models
from src.infrastructure.store.persistence import hydrate_store, make_flush_callback
from src.infrastructure.store.store import Store
from tests._products import default_test_packs

pytestmark = pytest.mark.unit


class CommitCountingSession:
    """A session that records how many times it was committed."""

    def __init__(self, session: Any) -> None:
        self._session = session
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1
        self._session.commit()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


@pytest.fixture
def db() -> Any:
    register_models(default_test_packs())
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    # The table has a FK to nodes; every test needs the parent row.
    session.execute(
        text(
            "INSERT INTO nodes (node_id, device_id, name, is_detached) VALUES ('node-1', 'aa:bb:cc', 'Row A', 0)"
        )
    )
    session.commit()
    return CommitCountingSession(session)


def _store(db: Any) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=True)
    store.register(PropertySyncSnapshot, persistent=True)
    store.set_persistence_callback(make_flush_callback(db))
    return store


def _snapshot(**entries: PropertySyncEntry) -> PropertySyncSnapshot:
    return PropertySyncSnapshot(node_id="node-1", entries={"envsns": dict(entries)})


class TestRoundTrip:
    def test_every_field_survives_a_write_and_a_rehydrate(self, db: Any) -> None:
        """What goes into the Store is what comes back out after a restart.

        Spelled out field by field rather than as one equality assertion so a
        column that silently stops being written names itself in the failure.
        """
        store = _store(db)
        store.put(
            PropertySyncSnapshot,
            "node-1",
            _snapshot(
                sample_interval=PropertySyncEntry(
                    desired=2,
                    reported=1,
                    sync_status="pending",
                    undo_value=1,
                    source_kind="operator",
                    source_subsystem="operator.device_control",
                    auto_captured=False,
                )
            ),
        )

        fresh = Store()
        fresh.register(NodeConfig, persistent=True)
        fresh.register(PropertySyncSnapshot, persistent=True)
        hydrate_store(fresh, db)

        entry = fresh.get(PropertySyncSnapshot, "node-1").get("envsns", "sample_interval")
        assert entry is not None
        assert entry.desired == 2
        assert entry.reported == 1
        assert entry.sync_status == "pending"
        assert entry.undo_value == 1
        assert entry.source_kind == "operator"
        assert entry.source_subsystem == "operator.device_control"
        assert entry.auto_captured is False

    @pytest.mark.parametrize("value", [0, -1, 345_000_000, 2.5, "abc", True, False, [1, 2], {"a": 1}])
    def test_values_of_every_shape_the_mesh_carries_round_trip(self, db: Any, value: Any) -> None:
        """The feature registry spans ints, floats, bools, strings and lists.

        SQLite gives a column declared JSON *numeric* affinity, so a scalar can
        come back as a native int or float rather than as JSON text. Worth
        pinning: a value that survives the write but returns as a string would
        make every equality check against the desired side quietly wrong.
        """
        store = _store(db)
        store.put(PropertySyncSnapshot, "node-1", _snapshot(x=PropertySyncEntry(desired=value, reported=value)))

        fresh = _store(db)
        hydrate_store(fresh, db)

        entry = fresh.get(PropertySyncSnapshot, "node-1").get("envsns", "x")
        assert entry is not None
        assert entry.desired == value
        assert type(entry.desired) is type(value)

    def test_a_property_dropped_from_the_snapshot_loses_its_row(self, db: Any) -> None:
        """Cancel and feature-mask prune remove properties; the rows must follow.

        A row left behind would be replayed to the device on the next restart —
        the exact failure mode the cancel path already guards against for the
        blob.
        """
        store = _store(db)
        store.put(
            PropertySyncSnapshot,
            "node-1",
            _snapshot(a=PropertySyncEntry(desired=1), b=PropertySyncEntry(desired=2)),
        )
        store.put(PropertySyncSnapshot, "node-1", _snapshot(a=PropertySyncEntry(desired=1)))

        rows = db.execute(text("SELECT prop FROM property_sync WHERE node_id = 'node-1'")).fetchall()
        assert [r[0] for r in rows] == ["a"]

    def test_deleting_the_snapshot_clears_every_row(self, db: Any) -> None:
        store = _store(db)
        store.put(
            PropertySyncSnapshot,
            "node-1",
            _snapshot(a=PropertySyncEntry(desired=1), b=PropertySyncEntry(desired=2)),
        )
        store.delete(PropertySyncSnapshot, "node-1")

        assert db.execute(text("SELECT COUNT(*) FROM property_sync")).scalar() == 0


class TestCommitProfile:
    def test_one_commit_per_put_regardless_of_property_count(self, db: Any) -> None:
        """This is why the Store record is per-node and not per-property.

        Store.put calls the persistence callback synchronously and the callback
        commits, so record granularity is commit granularity. A per-property
        record would have turned one poll that moved forty values into forty
        transactions.
        """
        store = _store(db)
        many = {f"p{i}": PropertySyncEntry(desired=i, reported=i) for i in range(40)}
        db.commits = 0

        store.put(PropertySyncSnapshot, "node-1", _snapshot(**many))

        assert db.commits == 1
        assert db.execute(text("SELECT COUNT(*) FROM property_sync")).scalar() == 40

    def test_hydration_does_not_write_back_what_it_just_read(self, db: Any) -> None:
        """Startup must not rewrite every row it loads.

        The persistence callback is installed before hydration runs, so a
        hydrate that went through ``put`` would commit once per record before
        the gateway had served a request — and the steady-state "zero table
        writes" guarantee could never hold.
        """
        store = _store(db)
        store.put(
            PropertySyncSnapshot,
            "node-1",
            _snapshot(a=PropertySyncEntry(desired=1), b=PropertySyncEntry(desired=2)),
        )

        fresh = _store(db)
        db.commits = 0
        hydrate_store(fresh, db)

        assert db.commits == 0, "hydration wrote back to the database"
        assert fresh.get(PropertySyncSnapshot, "node-1") is not None
