# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for auto_commission_node use case."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.commissioning.use_cases.commands.auto_commission import auto_commission_node
from src.core.devices.records import NodeConfig
from src.infrastructure.persistence.models.node_models import NodeModel
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_store() -> Store:
    """Create a Store with NodeConfig registered."""
    store = Store()
    store.register(NodeConfig)
    return store


def _make_config(
    node_id: str = "node-AA:BB:CC:DD:EE:01",
    device_id: str = "AA:BB:CC:DD:EE:01",
    name: str = "N-1",
) -> NodeConfig:
    return NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name=name,
    )


def _mock_settings() -> Any:
    """Create a mock Settings object."""
    settings = MagicMock()
    settings.DEV_GATEWAY_SITE_NAME = "Test Site"
    return settings


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAutoCommissionSkips:
    def test_skips_if_already_commissioned(self) -> None:
        """auto_commission_node returns None if device_id already in Store."""
        store = _make_store()
        config = _make_config()
        store.put(NodeConfig, config.node_id, config)

        db = MagicMock()
        alarm_registry = MagicMock()

        result = auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id="AA:BB:CC:DD:EE:01",
        )

        assert result is None
        # DB should not be touched
        db.add.assert_not_called()
        db.commit.assert_not_called()


@pytest.mark.unit
class TestAutoCommissionCreates:
    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_creates_node_config_in_store(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """auto_commission_node creates a NodeConfig in the Store."""
        mock_settings_fn.return_value = _mock_settings()

        # GatewayConfigService stubs
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None  # No GatewaySettingsModel row
        alarm_registry = MagicMock()

        store = _make_store()
        device_id = "FF:EE:DD:CC:BB:AA"

        result = auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        assert result == f"node-{device_id}"

        # Verify NodeConfig was placed in Store
        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None
        assert config.device_id == device_id
        assert config.name == "N-1"  # First auto-commissioned → N-1

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_populates_nv_config_node_position(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """Auto-commission additively writes the pyramid position into
        nv_config["node"] as decimicrodegrees so the resolver can serve
        auto-commissioned nodes. Position lives only in nv_config now — the
        deprecated lat/lng column has been removed."""
        from src.core.devices.rules.geo import calculate_pyramid_position

        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()

        store = _make_store()
        device_id = "FF:EE:DD:CC:BB:AA"

        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        # First auto-commissioned node -> pyramid index 0, gateway (40.0, -40.0).
        expected_lat, expected_lng = calculate_pyramid_position(40.0, -40.0, 0)

        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None
        assert config.nv_config[NODE_SET]["lat"] == round(expected_lat * 1e7)
        assert config.nv_config[NODE_SET]["lon"] == round(expected_lng * 1e7)

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_unlocated_site_commissions_the_device_without_a_position(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """With no site location there is nothing to place the device beside:
        it is still commissioned, but with no stored position and nothing
        pushed to it, so no invented coordinates reach the device."""
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=None, lng=None, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=None, lng=None)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        mesh_service = MagicMock()
        store = _make_store()
        device_id = "FF:EE:DD:CC:BB:AA"

        with patch("src.core.commissioning.use_cases.commands.auto_commission._push_allocated_position") as push:
            result = auto_commission_node(
                store=store,
                db=db,
                alarm_registry=MagicMock(),
                device_id=device_id,
                mesh_service=mesh_service,
            )

        assert result == f"node-{device_id}"
        config = store.get(NodeConfig, result)
        assert config is not None
        assert NODE_SET not in config.nv_config
        push.assert_not_called()

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_creates_db_record(self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any) -> None:
        """auto_commission_node adds NodeModel and AuditLogModel to DB."""
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()

        store = _make_store()
        device_id = "FF:EE:DD:CC:BB:AA"

        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        # Two db.add calls: NodeModel + AuditLogModel
        assert db.add.call_count == 2
        db.commit.assert_called_once()

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_db_record_has_no_commissioned_stamp(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """Auto-created rows are not commissioned, so commissioned_at and
        commissioned_by stay NULL until the wizard commissions the device
        (a stamped date made uncommissioned rows look commissioned
        to date-filtered queries)."""
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None

        auto_commission_node(
            store=_make_store(),
            db=db,
            alarm_registry=MagicMock(),
            device_id="FF:EE:DD:CC:BB:AA",
        )

        node_row = next(call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], NodeModel))
        assert node_row.commissioned_at is None
        assert node_row.commissioned_by is None

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_creates_alarm_manager_in_registry(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """auto_commission_node calls alarm_registry.get_or_create."""
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()

        store = _make_store()
        device_id = "FF:EE:DD:CC:BB:AA"

        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        alarm_registry.get_or_create.assert_called_once_with(f"node-{device_id}")

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_sequential_naming_counts_existing_auto_nodes(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """auto_commission_node names sequentially based on existing auto-commissioned count."""
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()

        store = _make_store()

        # Pre-populate store with 2 existing auto-commissioned nodes
        for i, mac in enumerate(["AA:AA:AA:AA:AA:01", "AA:AA:AA:AA:AA:02"]):
            store.put(
                NodeConfig,
                f"node-{mac}",
                NodeConfig(
                    node_id=f"node-{mac}",
                    device_id=mac,
                    name=f"N-{i + 1}",
                ),
            )

        device_id = "FF:EE:DD:CC:BB:AA"

        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None
        assert config.name == "N-3"  # 2 existing + 1 = N-3


@pytest.mark.unit
class TestAutoCommissionNameUniqueness:
    """The N-<n> allocator never hands out a name twice.

    A count-based allocator (N-{count(node-*) + 1}) reuses an
    already-allocated name whenever any node-* row is removed from the
    store between two auto-commission events, giving two nodes one name.
    The allocator takes max(parsed N)+1 over existing names instead.
    """

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_does_not_reuse_name_after_row_deletion(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """A count-based allocator would drop back after a row is removed and
        reuse the previously-allocated suffix. With max+1, the
        deleted slot is left unfilled and the next allocation gets max+1.
        """
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()
        store = _make_store()

        # A fleet at N-1 + N-2, with the N-1
        # row about to be deleted (e.g., dev-mocknet reset or operator
        # decommission). Add N-2 only — this mimics "N-1 was removed".
        store.put(
            NodeConfig,
            "node-AA:AA:AA:AA:AA:02",
            NodeConfig(
                node_id="node-AA:AA:AA:AA:AA:02",
                device_id="AA:AA:AA:AA:AA:02",
                name="N-2",
            ),
        )

        # Auto-commission a new device. A count+1 allocator would compute
        # count=1 → N-2 (collision!). With max+1 it computes max=2 → N-3.
        device_id = "BB:BB:BB:BB:BB:01"
        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None, "auto_commission did not create the NodeConfig"
        assert config.name == "N-3", (
            f"expected N-3 (max+1 over existing N-2), got {config.name!r} — "
            "a name reused from an existing node would duplicate it"
        )

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_renamed_rows_do_not_affect_allocator(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """User-renamed auto-commissioned rows (name → something non-default) are
        excluded from the allocator's max computation. The new name is allocated
        relative to surviving N-<n> names only.
        """
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()
        store = _make_store()

        # An auto-commissioned node that was later renamed by the operator,
        # plus an auto-commissioned node that still has its N-<n> name.
        store.put(
            NodeConfig,
            "node-AA:AA:AA:AA:AA:01",
            NodeConfig(
                node_id="node-AA:AA:AA:AA:AA:01",
                device_id="AA:AA:AA:AA:AA:01",
                name="Sensor-North",  # renamed by operator
            ),
        )
        store.put(
            NodeConfig,
            "node-AA:AA:AA:AA:AA:02",
            NodeConfig(
                node_id="node-AA:AA:AA:AA:AA:02",
                device_id="AA:AA:AA:AA:AA:02",
                name="N-5",  # still has auto-allocated name
            ),
        )

        device_id = "CC:CC:CC:CC:CC:01"
        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None
        # max+1 over the N-<n> name set {"N-5"} → "N-6". The renamed row
        # 'Sensor-North' is correctly ignored.
        assert config.name == "N-6", f"expected N-6 (max+1 ignoring renamed row), got {config.name!r}"

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_high_number_in_use_extends_past_it(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        """If an operator has manually renamed a row to 'N-9999', the next
        auto-commission honors that as the high-water mark and allocates
        N-10000 — preserving the uniqueness invariant even when the N-<n>
        namespace has unusual values.
        """
        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)

        db = MagicMock()
        db.query.return_value.first.return_value = None
        alarm_registry = MagicMock()
        store = _make_store()

        store.put(
            NodeConfig,
            "node-AA:AA:AA:AA:AA:01",
            NodeConfig(
                node_id="node-AA:AA:AA:AA:AA:01",
                device_id="AA:AA:AA:AA:AA:01",
                name="N-9999",
            ),
        )

        device_id = "DD:DD:DD:DD:DD:01"
        auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
        )

        config = store.get(NodeConfig, f"node-{device_id}")
        assert config is not None
        assert config.name == "N-10000"


@pytest.mark.unit
class TestAutoCommissionErrorHandling:
    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    def test_rolls_back_on_error(self, mock_settings_fn: Any) -> None:
        """auto_commission_node rolls back DB on exception and returns None."""
        mock_settings_fn.side_effect = RuntimeError("settings broken")

        db = MagicMock()
        alarm_registry = MagicMock()
        store = _make_store()

        result = auto_commission_node(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id="FF:EE:DD:CC:BB:AA",
        )

        assert result is None
        db.rollback.assert_called_once()

        # Nothing should be in the Store
        assert store.get_all(NodeConfig) == []


@pytest.mark.unit
class TestDiscoveredDeviceDefaults:
    """A pack records its defaults for the new node (``PackRegistration.discovered_device_defaults``)."""

    def _commission(self, store: Store, db: Any) -> str | None:
        target = "src.core.commissioning.use_cases.commands.auto_commission"
        with (
            patch(f"{target}.get_settings", return_value=_mock_settings()),
            patch(f"{target}.GatewayConfigService") as gw_svc,
            patch(f"{target}.GatewaySettingsModel"),
        ):
            gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)
            return auto_commission_node(store=store, db=db, alarm_registry=MagicMock(), device_id="FF:EE:DD:CC:BB:AA")

    def test_the_pack_records_its_default_once_the_node_is_stored(self) -> None:
        seen: list[tuple[Any, Any, str, Any]] = []

        def paint_buoy(store: Any, db: Any, node_id: str) -> None:
            seen.append((store, db, node_id, store.get(NodeConfig, node_id)))

        reset_to([PackRegistration(id="buoy", discovered_device_defaults=(paint_buoy,))])
        store, db = _make_store(), MagicMock()

        node_id = self._commission(store, db)

        assert node_id == "node-FF:EE:DD:CC:BB:AA"
        [(seen_store, seen_db, seen_id, config)] = seen
        assert (seen_store, seen_db, seen_id) == (store, db, node_id)
        assert config is not None, "the default is recorded after the node's record is stored"

    def test_a_default_that_raises_does_not_stop_the_commission(self) -> None:
        def broken(_store: Any, _db: Any, _node_id: str) -> None:
            raise RuntimeError("buoy paint ran out")

        reset_to([PackRegistration(id="buoy", discovered_device_defaults=(broken,))])
        store, db = _make_store(), MagicMock()

        assert self._commission(store, db) == "node-FF:EE:DD:CC:BB:AA"
        assert store.get(NodeConfig, "node-FF:EE:DD:CC:BB:AA") is not None
        db.rollback.assert_not_called()

    def test_without_a_pack_the_node_is_commissioned_with_its_record_alone(self) -> None:
        reset_to([])
        store = _make_store()

        assert self._commission(store, MagicMock()) == "node-FF:EE:DD:CC:BB:AA"
        assert len(store.get_all(NodeConfig)) == 1


@pytest.mark.unit
class TestAutoCommissionBesideALegacyId:
    """A gateway upgraded from 0.7.0 holds rows minted ``WP-AUTO-<device_id>``.

    The record id is opaque: nothing reads its prefix, so a new row mints
    ``node-<device_id>`` beside the old one and takes the next place in the
    formation and the next default name.
    """

    @patch("src.core.commissioning.use_cases.commands.auto_commission.get_settings")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewayConfigService")
    @patch("src.core.commissioning.use_cases.commands.auto_commission.GatewaySettingsModel")
    def test_a_new_row_mints_the_new_id_and_takes_the_next_place(
        self, mock_gw_model: Any, mock_gw_svc: Any, mock_settings_fn: Any
    ) -> None:
        from src.core.devices.rules.geo import calculate_pyramid_position

        mock_settings_fn.return_value = _mock_settings()
        mock_gw_svc.get_default_config.return_value = MagicMock(lat=40.0, lng=-40.0, timezone="UTC", site_name="Test")
        mock_gw_svc.merge_with_defaults.return_value = MagicMock(lat=40.0, lng=-40.0)
        db = MagicMock()
        db.query.return_value.first.return_value = None

        store = _make_store()
        legacy = _make_config(node_id="WP-AUTO-AA:BB:CC:DD:EE:01", device_id="AA:BB:CC:DD:EE:01", name="N-1")
        store.put(NodeConfig, legacy.node_id, legacy)

        device_id = "AA:BB:CC:DD:EE:02"
        result = auto_commission_node(store=store, db=db, alarm_registry=MagicMock(), device_id=device_id)

        assert result == f"node-{device_id}"
        config = store.get(NodeConfig, result)
        assert config is not None
        assert config.name == "N-2"
        expected_lat, expected_lng = calculate_pyramid_position(40.0, -40.0, 1)
        assert config.nv_config[NODE_SET]["lat"] == round(expected_lat * 1e7)
        assert config.nv_config[NODE_SET]["lon"] == round(expected_lng * 1e7)
        assert store.get(NodeConfig, legacy.node_id) == legacy

    def test_a_device_with_a_legacy_row_is_not_commissioned_again(self) -> None:
        store = _make_store()
        legacy = _make_config(node_id="WP-AUTO-AA:BB:CC:DD:EE:01", device_id="AA:BB:CC:DD:EE:01", name="N-1")
        store.put(NodeConfig, legacy.node_id, legacy)
        db = MagicMock()

        result = auto_commission_node(store=store, db=db, alarm_registry=MagicMock(), device_id=legacy.device_id)

        assert result is None
        db.add.assert_not_called()
