# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the Store persistence layer.

Tests hydrate_store() and the flush callback using mock ORM objects.
No real database — we mock the SQLAlchemy session and model queries.
"""

from dataclasses import dataclass
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.core.devices.records import NodeConfig
from src.infrastructure.store.persistence import hydrate_store, make_flush_callback
from src.infrastructure.store.store import Store
from tests._products import default_test_packs

pytestmark = pytest.mark.unit


@dataclass
class FakeNodeRow:
    """Mimics NodeModel columns for testing."""

    node_id: str
    device_id: str
    name: str
    lat: float | None = None
    lng: float | None = None
    commissioned_at: None = None
    commissioned_by: str | None = None
    is_detached: bool = False
    nv_config: dict[str, Any] | None = None
    feature_mask: int | None = None


def _make_store() -> Store:
    store = Store()
    store.register(NodeConfig, persistent=True)
    return store


class TestHydrateStore:
    def test_hydrates_nodes(self, db: Any) -> None:
        from datetime import UTC, datetime

        from src.infrastructure.persistence.models.node_models import NodeModel

        db.add(
            NodeModel(
                node_id="node-1",
                device_id="aa:bb:cc",
                name="Row A",
                commissioned_at=datetime(2026, 10, 1, tzinfo=UTC).replace(tzinfo=None),
                commissioned_by="operator@example.com",
                nv_config={"envsns": {"temp_high": 40.0}},
            )
        )
        db.commit()
        store = _make_store()

        counts = hydrate_store(store, db)

        assert counts == {"NodeConfig": 1, "PropertySyncSnapshot": 0}
        wc = store.get(NodeConfig, "node-1")
        assert wc is not None
        assert wc.device_id == "aa:bb:cc"
        assert wc.commissioned_by == "operator@example.com", (
            "the actor must survive a restart — it is stored precisely so the "
            "gateway can answer 'who commissioned this?' from its own record"
        )
        assert not hasattr(wc, "device_type")


class TestFlushCallback:
    def test_flush_node_config_update(self) -> None:
        db = MagicMock()
        mock_row = MagicMock()
        mock_query = MagicMock()
        mock_query.filter_by.return_value.first.return_value = mock_row
        db.query.return_value = mock_query

        callback = make_flush_callback(db)
        config = NodeConfig(
            node_id="node-1",
            device_id="aa:bb",
            name="Updated",
        )

        # NodeModel is imported lazily inside _flush_node_config —
        # patch at the canonical model location now used by persistence.
        with patch("src.infrastructure.persistence.models.node_models.NodeModel"):
            callback(NodeConfig, "node-1", config)

        assert mock_row.name == "Updated"
        db.commit.assert_called()

    def test_flush_writes_the_commissioning_actor(self) -> None:
        """The `commissioned_by` column has existed since the initial schema but
        had no writer, so the gateway could not say who put a device in service."""
        db = MagicMock()
        mock_row = MagicMock()
        mock_query = MagicMock()
        mock_query.filter_by.return_value.first.return_value = mock_row
        db.query.return_value = mock_query

        callback = make_flush_callback(db)
        config = NodeConfig(
            node_id="node-1",
            device_id="aa:bb",
            name="Row A",
            commissioned_by="operator@example.com",
        )

        with patch("src.infrastructure.persistence.models.node_models.NodeModel"):
            callback(NodeConfig, "node-1", config)

        assert mock_row.commissioned_by == "operator@example.com"

    def test_flush_clears_the_stamp_when_a_device_leaves_service(self) -> None:
        """The stamp is cleared, not left behind, when service is withdrawn.

        Stamps on uncommissioned rows once had to be nulled in every gateway's
        stored rows: a lingering commissioned_at makes an out-of-service
        device look in-service to every date-filtered query. Decommissioning is
        non-destructive about name, calibration and NV goals — not about the
        record of being in service.
        """
        db = MagicMock()
        mock_row = MagicMock()
        mock_row.commissioned_at = "a stale datetime"
        mock_row.commissioned_by = "whoever commissioned it"
        mock_query = MagicMock()
        mock_query.filter_by.return_value.first.return_value = mock_row
        db.query.return_value = mock_query

        callback = make_flush_callback(db)
        config = NodeConfig(
            node_id="node-1",
            device_id="aa:bb",
            name="Row A",
            commissioned_at=None,
            commissioned_by=None,
        )

        with patch("src.infrastructure.persistence.models.node_models.NodeModel"):
            callback(NodeConfig, "node-1", config)

        assert mock_row.commissioned_at is None
        assert mock_row.commissioned_by is None

    def test_flush_node_config_delete(self) -> None:
        db = MagicMock()
        mock_query = MagicMock()
        db.query.return_value = mock_query

        callback = make_flush_callback(db)

        # Same lazy-import pattern: patch at the canonical model location.
        with patch("src.infrastructure.persistence.models.node_models.NodeModel"):
            callback(NodeConfig, "node-1", None)

        mock_query.filter_by.assert_called_with(node_id="node-1")
        mock_query.filter_by.return_value.delete.assert_called()

    def test_flush_unknown_type_no_error(self) -> None:
        db = MagicMock()
        callback = make_flush_callback(db)
        # Should log debug but not crash
        callback(type("UnknownType", (), {}), "key", None)
        db.commit.assert_not_called()


class TestFeatureMask:
    """The device-type mask must survive the round trip through the DB.

    It is the one thing that lets the gateway rebuild device roles at boot
    instead of showing every commissioned device as "Unknown" until its own
    first poll arrives.
    """

    def test_hydrate_loads_the_mask(self) -> None:
        store = _make_store()
        db = MagicMock()
        rows = {
            "NodeModel": [
                FakeNodeRow(
                    node_id="node-1",
                    device_id="aa:bb",
                    name="Sensor 1",
                    feature_mask=0x39,
                )
            ],
            "PropertySyncModel": [],
        }

        def _query(model: Any) -> MagicMock:
            q = MagicMock()
            q.all.return_value = rows.get(model.__name__, [])
            return q

        db.query.side_effect = _query
        hydrate_store(store, db)

        assert store.get(NodeConfig, "node-1").feature_mask == 0x39

    def test_hydrate_keeps_never_observed_as_none(self) -> None:
        """NULL is not 0. A row written before the column existed has never had
        its mask observed, and boot seeding must skip it rather than seed a
        device that declares no features."""
        store = _make_store()
        db = MagicMock()
        rows = {
            "NodeModel": [FakeNodeRow(node_id="node-2", device_id="cc:dd", name="Old row")],
            "PropertySyncModel": [],
        }

        def _query(model: Any) -> MagicMock:
            q = MagicMock()
            q.all.return_value = rows.get(model.__name__, [])
            return q

        db.query.side_effect = _query
        hydrate_store(store, db)

        assert store.get(NodeConfig, "node-2").feature_mask is None

    def test_flush_writes_the_mask_on_an_existing_row(self) -> None:
        db = MagicMock()
        mock_row = MagicMock()
        mock_query = MagicMock()
        mock_query.filter_by.return_value.first.return_value = mock_row
        db.query.return_value = mock_query

        callback = make_flush_callback(db)
        config = NodeConfig(node_id="node-1", device_id="aa:bb", name="Sensor 1", feature_mask=0x39)

        with patch("src.infrastructure.persistence.models.node_models.NodeModel"):
            callback(NodeConfig, "node-1", config)

        assert mock_row.feature_mask == 0x39

    def test_flush_writes_the_mask_on_a_new_row(self) -> None:
        """The insert branch needs it too: a device commissioned and polled in
        the same session creates its row here, and a row created without the
        mask keeps NULL until the mask next *changes* — which, with a
        change-gated writer, may be never."""
        db = MagicMock()
        mock_query = MagicMock()
        mock_query.filter_by.return_value.first.return_value = None
        db.query.return_value = mock_query

        callback = make_flush_callback(db)
        config = NodeConfig(node_id="node-9", device_id="ee:ff", name="Fresh", feature_mask=0x39)

        with patch("src.infrastructure.persistence.models.node_models.NodeModel") as model:
            callback(NodeConfig, "node-9", config)

        assert model.call_args.kwargs["feature_mask"] == 0x39


@pytest.fixture
def db() -> Any:
    """A real in-memory SQLite: the claims below are about what lands in the
    table's columns, which a mocked session would agree with either way."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from src.infrastructure.database import Base, register_models

    register_models(default_test_packs())
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


class TestAgainstARealDatabase:
    def test_a_node_saves_and_survives_a_restart(self, db: Any) -> None:
        store = _make_store()
        store.set_persistence_callback(make_flush_callback(db))

        store.put(NodeConfig, "node-1", NodeConfig(node_id="node-1", device_id="aa:bb", name="A"))

        rebooted = _make_store()
        hydrate_store(rebooted, db)
        node = rebooted.get(NodeConfig, "node-1")
        assert node is not None
        assert node.device_id == "aa:bb"
