# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's own Store records (``PackRegistration.store_records``), with a test pack's record."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.devices.pack_records import PACK_STORE_RECORDS, PackStoreRecord
from src.core.devices.records import NodeConfig, PropertySyncSnapshot
from src.infrastructure.store.persistence import hydrate_store, make_flush_callback
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit


@dataclass(frozen=True)
class BuoyColour:
    """The test pack's record: the colour a node's buoy is painted."""

    node_id: str
    colour: str


class BuoyTable:
    """The test pack's own table, which only its load and save read and write."""

    def __init__(self, **rows: str) -> None:
        self.rows = dict(rows)
        self.sessions: list[Any] = []

    def load(self, session: Any) -> list[tuple[str, BuoyColour]]:
        self.sessions.append(session)
        return [(key, BuoyColour(key, colour)) for key, colour in self.rows.items()]

    def save(self, session: Any, key: str, record: BuoyColour | None) -> None:
        self.sessions.append(session)
        if record is None:
            self.rows.pop(key, None)
        else:
            self.rows[key] = record.colour

    def record(self) -> PackStoreRecord:
        return PackStoreRecord(
            record_type=BuoyColour,
            load=self.load,
            save=self.save,
            per_node=True,
            detail_fields=lambda record: {"buoy_colour": record.colour if record else None},
        )


@pytest.fixture
def db() -> Any:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.infrastructure.database import Base, register_models

    register_models([])
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _store(db: Any) -> Store:
    """A Store set up as the gateway's startup sets it up."""
    store = Store()
    store.register(NodeConfig, persistent=True)
    store.register(PropertySyncSnapshot, persistent=True)
    PACK_STORE_RECORDS.register_with(store, NodeConfig)
    store.set_persistence_callback(make_flush_callback(db))
    return store


def _compose(table: BuoyTable) -> None:
    reset_to([PackRegistration(id="buoy", store_records=(table.record(),))])


def test_the_pack_s_stored_records_are_hydrated_at_startup(db: Any) -> None:
    table = BuoyTable(**{"node-1": "red"})
    _compose(table)
    store = _store(db)

    counts = hydrate_store(store, db)

    assert store.get(BuoyColour, "node-1") == BuoyColour("node-1", "red")
    assert counts["BuoyColour"] == 1
    assert table.sessions == [db], "the pack reads its table with the startup's session"


def test_a_put_and_a_delete_are_saved_by_the_pack(db: Any) -> None:
    table = BuoyTable()
    _compose(table)
    store = _store(db)

    store.put(BuoyColour, "node-1", BuoyColour("node-1", "green"))
    assert table.rows == {"node-1": "green"}

    store.delete(BuoyColour, "node-1")
    assert table.rows == {}


def test_a_per_node_record_is_deleted_with_its_node(db: Any) -> None:
    table = BuoyTable()
    _compose(table)
    store = _store(db)
    store.put(NodeConfig, "node-1", NodeConfig(node_id="node-1", device_id="aa:bb", name="A"))
    store.put(BuoyColour, "node-1", BuoyColour("node-1", "green"))

    store.delete(NodeConfig, "node-1")

    assert store.get(BuoyColour, "node-1") is None
    assert table.rows == {}, "the pack's row goes with the node"


def test_a_per_node_record_fills_its_node_s_detail(db: Any) -> None:
    _compose(BuoyTable())
    store = _store(db)
    store.put(BuoyColour, "node-1", BuoyColour("node-1", "green"))

    assert PACK_STORE_RECORDS.detail_fields(store, "node-1") == {"buoy_colour": "green"}
    assert PACK_STORE_RECORDS.detail_fields(store, "node-2") == {"buoy_colour": None}


def test_without_the_pack_the_store_has_no_such_type(db: Any) -> None:
    reset_to([])
    store = _store(db)

    hydrate_store(store, db)

    assert not store.is_registered(BuoyColour)
    assert PACK_STORE_RECORDS.detail_fields(store, "node-1") == {}


def test_a_type_two_packs_declare_stops_startup() -> None:
    record = BuoyTable().record()
    with pytest.raises(ValueError, match="BuoyColour"):
        reset_to([PackRegistration(id="a", store_records=(record,)), PackRegistration(id="b", store_records=(record,))])


def test_a_core_type_stops_startup() -> None:
    record = PackStoreRecord(record_type=NodeConfig, load=lambda _s: [], save=lambda _s, _k, _r: None)
    with pytest.raises(ValueError, match="NodeConfig"):
        reset_to([PackRegistration(id="a", store_records=(record,))])
