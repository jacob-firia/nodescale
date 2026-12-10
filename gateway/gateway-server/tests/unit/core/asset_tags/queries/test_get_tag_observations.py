# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_tag_observations_query."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.asset_tags.use_cases.queries.get_tag_observations import (
    get_tag_observations_query,
)
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import TagObservationsResponse
from src.core.devices.records import NodeConfig

pytestmark = pytest.mark.unit


NODE_A = "AA:BB:CC:DD:EE:01"
NODE_B = "AA:BB:CC:DD:EE:02"
NODE_C = "AA:BB:CC:DD:EE:03"
MAC_A = 0x001122334455
MAC_A_STR = "00:11:22:33:44:55"


class _FakeStore:
    """Store stub serving NodeConfig rows for the device→node id map."""

    def __init__(self, configs: list[NodeConfig] | None = None) -> None:
        self._configs = configs or []

    def get_all(self, record_type: Any) -> list[Any]:
        if record_type is NodeConfig:
            return list(self._configs)
        return []


def _store_identity(*device_ids: str) -> _FakeStore:
    """Configs whose node_id equals the device_id (integration-test style)."""
    return _FakeStore([NodeConfig(node_id=d, device_id=d, name=d) for d in device_ids])


def _at(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


def _populate(reg: AssetTagRegistry, mac: int, by: str, rssi: float, t: datetime) -> None:
    reg.ingest(by, {"tag_count": 1, "tag_mac": [mac], "tag_rssi": [rssi]}, t)


class TestGetTagObservationsQuery:
    def test_unknown_mac_raises_lookup_error(self) -> None:
        with pytest.raises(LookupError):
            get_tag_observations_query(
                registry=AssetTagRegistry(),
                store=_FakeStore(),
                mac=MAC_A_STR,
                threshold_dbm=-80.0,
            )

    def test_malformed_mac_raises_value_error(self) -> None:
        for bad in ("nonsense", "00:11:22:33:44", "00:11:22:33:44:5g", ""):
            with pytest.raises(ValueError, match="is not a valid 48-bit MAC address"):
                get_tag_observations_query(
                    registry=AssetTagRegistry(),
                    store=_FakeStore(),
                    mac=bad,
                    threshold_dbm=-80.0,
                )

    def test_mac_parse_is_case_insensitive(self) -> None:
        registry = AssetTagRegistry()
        _populate(registry, MAC_A, NODE_A, -50.0, _at(1_700_000_000.0))

        result = get_tag_observations_query(
            registry=registry,
            store=_store_identity(NODE_A),
            mac="00:11:22:33:44:55".upper(),
            threshold_dbm=-80.0,
        )
        assert isinstance(result, TagObservationsResponse)
        assert result.tag_mac == MAC_A_STR
        assert len(result.observations) == 1

    def test_rows_sorted_strongest_first(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -74.0, t0)
        _populate(registry, MAC_A, NODE_B, -48.0, _at(1_700_000_005.0))
        _populate(registry, MAC_A, NODE_C, -63.0, _at(1_700_000_010.0))

        result = get_tag_observations_query(
            registry=registry,
            store=_store_identity(NODE_A, NODE_B, NODE_C),
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        assert [r.node_id for r in result.observations] == [NODE_B, NODE_C, NODE_A]
        assert [r.rssi_dbm for r in result.observations] == [-48.0, -63.0, -74.0]

    def test_threshold_filters_weak_observations(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -48.0, t0)
        _populate(registry, MAC_A, NODE_B, -85.0, t0)

        result = get_tag_observations_query(
            registry=registry,
            store=_store_identity(NODE_A, NODE_B),
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        assert [r.node_id for r in result.observations] == [NODE_A]
        assert result.threshold_dbm == -80.0

    def test_known_tag_heard_by_nobody_returns_empty_list(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -50.0, t0)
        # NODE_A later reports "I see nothing" — its observation is pruned but
        # the tag entity survives (registry-level view is sticky).
        registry.ingest(NODE_A, {"tag_count": 0, "tag_mac": [], "tag_rssi": []}, _at(1_700_000_010.0))

        result = get_tag_observations_query(
            registry=registry,
            store=_store_identity(NODE_A),
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        assert result.observations == []

    def test_row_carries_observation_fields(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate(registry, MAC_A, NODE_A, -50.0, t0)
        _populate(registry, MAC_A, NODE_A, -52.0, _at(1_700_000_005.0))

        result = get_tag_observations_query(
            registry=registry,
            store=_store_identity(NODE_A),
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        row = result.observations[0]
        assert row.node_id == NODE_A
        assert row.device_id == NODE_A
        assert row.rssi_dbm == -52.0
        assert row.last_seen_at == _at(1_700_000_005.0)
        assert row.sighting_count == 2

    def test_translates_device_id_to_node_id(self) -> None:
        """Registry keys observations by device_id; the wizard list keys rows
        by NodeConfig.node_id (e.g. node-<device>). The query must
        return the config-level id so the frontend join is direct.
        """
        registry = AssetTagRegistry()
        device_id = "tst_node-2"
        _populate(registry, MAC_A, device_id, -50.0, _at(1_700_000_000.0))
        store = _FakeStore(
            [
                NodeConfig(
                    node_id=f"node-{device_id}",
                    device_id=device_id,
                    name="",
                )
            ]
        )

        result = get_tag_observations_query(
            registry=registry,
            store=store,
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        row = result.observations[0]
        assert row.node_id == f"node-{device_id}"
        assert row.device_id == device_id

    def test_unmapped_device_falls_back_to_device_id(self) -> None:
        registry = AssetTagRegistry()
        _populate(registry, MAC_A, "orphan-device", -50.0, _at(1_700_000_000.0))

        result = get_tag_observations_query(
            registry=registry,
            store=_FakeStore(),
            mac=MAC_A_STR,
            threshold_dbm=-80.0,
        )
        assert result.observations[0].node_id == "orphan-device"
