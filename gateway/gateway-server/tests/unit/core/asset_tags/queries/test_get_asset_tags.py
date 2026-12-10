# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for get_asset_tags_query."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.asset_tags.use_cases.queries.get_asset_tags import get_asset_tags_query
from src.core.asset_tags.use_cases.schemas.asset_tag_schemas import AssetTagSummary
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


def _empty_repo() -> MagicMock:
    """Return a no-op repo stub with no commissioned tags."""
    repo = MagicMock()
    repo.list_all.return_value = []
    return repo


NODE_A = "AA:BB:CC:DD:EE:01"
NODE_B = "AA:BB:CC:DD:EE:02"
NODE_C = "AA:BB:CC:DD:EE:03"
MAC_A = 0x001122334455
MAC_B = 0xAABBCCDDEEFF


def _at(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


def _commissioned(device_id: str, lat: float | None, lng: float | None) -> NodeConfig:
    """Build a commissioned NodeConfig with position in nv_config["node"].

    ``lat``/``lng`` are decimal degrees for readability; they are stored as
    decimicrodegree integers (degrees * 1e7) under nv_config["node"], which
    is the source of truth resolve_node_latlng reads. A None axis or the
    (0.0, 0.0) sentinel yields no resolvable position (empty nv_config), so the
    node is not an anchor — matching the resolver's "unset" rule.
    """
    has_position = lat is not None and lng is not None and not (lat == 0.0 and lng == 0.0)
    nv_config: dict[str, Any] = {NODE_SET: {"lat": round(lat * 1e7), "lon": round(lng * 1e7)}} if has_position else {}
    return NodeConfig(
        node_id=device_id,
        device_id=device_id,
        name=device_id,
        nv_config=nv_config,
    )


class _StubStore(Store):
    """Hand-built store stub serving canned configs and their positions.

    Subclasses ``Store`` so it satisfies the nominal type at the
    ``get_asset_tags_query(store=...)`` boundary; overrides ``get_all``
    to short-circuit registration and return the canned configs.

    Anchor positions come from the per-property sync table, so each config's
    fixture ``nv_config`` is translated here into the reported side of a
    snapshot. That keeps ``_commissioned`` readable as "this device is at these
    coordinates" while the query reads them where production stores them.
    """

    def __init__(self, configs: list[NodeConfig]) -> None:
        super().__init__()
        self._configs = configs
        self._snapshots = {
            cfg.node_id: PropertySyncSnapshot(
                node_id=cfg.node_id,
                entries={
                    fs: {prop: PropertySyncEntry(reported=value) for prop, value in props.items()}
                    for fs, props in (cfg.nv_config or {}).items()
                },
            )
            for cfg in configs
        }

    def get_all(self, record_type: type) -> list[Any]:
        if record_type is NodeConfig:
            return list(self._configs)
        return []

    def is_registered(self, record_type: type) -> bool:
        return record_type in (NodeConfig, PropertySyncSnapshot)

    def get(self, record_type: type, key: str) -> Any:
        if record_type is PropertySyncSnapshot:
            return self._snapshots.get(key)
        return None


def _populate_registry(registry: AssetTagRegistry, mac: int, by: str, rssi: float, t: datetime) -> None:
    """Send a single-tag snapshot from ``by`` at time ``t``.

    Each call models one TAGCTL poll where ``by`` reports exactly one tag.
    Per-node observations are pruned on each ingest, so calling this
    twice for different MACs leaves only the most recent tag in ``by``'s
    observation map. Tests that need ``by`` to currently see multiple
    tags should call ``registry.ingest`` directly with a multi-MAC payload.
    """
    registry.ingest(
        by,
        {"tag_count": 1, "tag_mac": [mac], "tag_rssi": [rssi]},
        t,
    )


class TestGetAssetTagsQuery:
    def test_empty_registry_returns_empty_paginated_list(self) -> None:
        result = get_asset_tags_query(
            registry=AssetTagRegistry(),
            store=_StubStore([]),
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert result.items == []
        assert result.total_count == 0
        assert result.has_more is False

    def test_tag_with_no_qualifying_observations_dropped(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, MAC_A, NODE_A, -80.0, t0)  # below -60 threshold
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert result.items == []
        assert result.total_count == 0

    def test_tag_with_qualifying_observation_returned(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t0)
        store = _StubStore([_commissioned(NODE_A, 5.0, 5.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert len(result.items) == 1
        item = result.items[0]
        assert isinstance(item, AssetTagSummary)
        assert item.last_seen_by == NODE_A
        # Sole qualifying observer is also the strongest by definition.
        assert item.strongest_device_id == NODE_A
        assert item.observing_node_count == 1
        assert item.strongest_rssi_dbm == -50.0
        # One commissioned anchor -> single_anchor_proximity position (V1 fallback).
        assert item.position is not None
        assert item.position.n_anchors == 1
        assert item.position.method == "single_anchor_proximity"
        assert item.position.lat == 5.0
        assert item.position.lng == 5.0

    def test_strongest_device_id_picks_observer_with_highest_rssi(self) -> None:
        """``strongest_device_id`` must reflect signal strength,
        not the most-recent reporter (``last_seen_by``).

        Order the ingests so `NODE_B` is the most recent reporter while `NODE_A`
        holds the higher-RSSI observation. A naive "last reporter ==
        strongest" implementation would return `NODE_B`; the correct answer
        is `NODE_A`.
        """
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)
        _populate_registry(registry, MAC_A, NODE_A, -45.0, t0)  # stronger
        _populate_registry(registry, MAC_A, NODE_B, -70.0, t1)  # most recent
        store = _StubStore(
            [
                _commissioned(NODE_A, 1.0, 1.0),
                _commissioned(NODE_B, 10.0, 0.0),
            ]
        )

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-80.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert len(result.items) == 1
        item = result.items[0]
        assert item.last_seen_by == NODE_B  # most recent reporter
        assert item.strongest_device_id == NODE_A  # highest RSSI
        assert item.strongest_rssi_dbm == -45.0
        assert item.observing_node_count == 2

    def test_strongest_device_id_excludes_observers_below_threshold(self) -> None:
        """If the strongest observer is below the read-time threshold,
        it must not be picked — the next strongest among qualifying
        observers wins. Prevents a noisy distant hit from masking a
        closer reporter that was filtered out.
        """
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        # `NODE_A` sees the tag at -65 (below threshold of -60).
        # `NODE_B` sees it at -55 (qualifies).
        _populate_registry(registry, MAC_A, NODE_A, -65.0, t0)
        _populate_registry(registry, MAC_A, NODE_B, -55.0, t0)
        store = _StubStore(
            [
                _commissioned(NODE_A, 1.0, 1.0),
                _commissioned(NODE_B, 10.0, 0.0),
            ]
        )

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert len(result.items) == 1
        item = result.items[0]
        # Only `NODE_B` qualifies, so it is also the strongest among qualifying.
        assert item.strongest_device_id == NODE_B
        assert item.strongest_rssi_dbm == -55.0
        assert item.observing_node_count == 1

    def test_tag_with_two_anchors_gets_position(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t0)
        _populate_registry(registry, MAC_A, NODE_B, -50.0, t0)
        store = _StubStore(
            [
                _commissioned(NODE_A, 1.0, 1.0),
                _commissioned(NODE_B, 10.0, 0.0),
            ]
        )

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert len(result.items) == 1
        item = result.items[0]
        assert item.position is not None
        assert item.position.n_anchors == 2
        assert item.observing_node_count == 2

    def test_node_without_coordinates_excluded_from_position_anchors(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t0)
        _populate_registry(registry, MAC_A, NODE_B, -50.0, t0)
        store = _StubStore(
            [
                _commissioned(NODE_A, 1.0, 1.0),
                _commissioned(NODE_B, None, None),  # no lat/lng -> not an anchor
            ]
        )

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        item = result.items[0]
        # Only `NODE_A` has coordinates -> single_anchor_proximity. (The gate
        # is lat/lng presence alone; commissioning state isn't
        # consulted, so a coords-less node is what gets excluded here.)
        assert item.position is not None
        assert item.position.n_anchors == 1
        assert item.position.method == "single_anchor_proximity"
        # Both nodes still show in observing count (they observed the tag).
        assert item.observing_node_count == 2

    def test_uncommissioned_node_with_coordinates_included_as_anchor(self) -> None:
        """A node with lat/lng anchors even when uncommissioned.

        The asset-tag position estimator anchors on any
        node with known coordinates, mirroring the site-map's render
        rule. Requiring the node to be commissioned would silently drop
        sitemap-rendered nodes (auto-commissioning sets lat/lng but
        leaves the device uncommissioned) from tag positioning — so tags
        would appear in ``/tags/table`` but not on the site-map overlay.
        """
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t0)
        store = _StubStore(
            [
                NodeConfig(
                    node_id=NODE_A,
                    device_id=NODE_A,
                    name=NODE_A,
                    # 100000000 -> 10.0, 200000000 -> 20.0 (decimicrodegrees).
                    nv_config={NODE_SET: {"lat": 100000000, "lon": 200000000}},
                ),
            ]
        )

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert len(result.items) == 1
        item = result.items[0]
        assert item.position is not None
        assert item.position.method == "single_anchor_proximity"
        assert item.position.n_anchors == 1
        assert item.position.lat == 10.0
        assert item.position.lng == 20.0

    def test_results_sorted_by_last_seen_at_desc(self) -> None:
        registry = AssetTagRegistry()
        t_old = _at(1_700_000_000.0)
        t_new = _at(1_700_000_500.0)
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t_old)
        _populate_registry(registry, MAC_B, NODE_A, -50.0, t_new)
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        # MAC_B = 0xAABBCC...FF should be first (newer timestamp).
        assert result.items[0].mac.endswith("ff")

    def test_pagination_total_count_reflects_full_filtered_set(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        # `NODE_A` reports five tags in a single snapshot so they all retain
        # their per-node observation under the new prune-on-ingest rule.
        registry.ingest(
            NODE_A,
            {
                "tag_count": 5,
                "tag_mac": [MAC_A + i for i in range(5)],
                "tag_rssi": [-50.0] * 5,
            },
            t0,
        )
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=2,
            repo=_empty_repo(),
        )
        assert len(result.items) == 2
        assert result.total_count == 5
        assert result.has_more is True

    def test_mac_formatted_as_colon_separated_hex(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        _populate_registry(registry, 0x001122334455, NODE_A, -50.0, t0)
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
        )
        assert result.items[0].mac == "00:11:22:33:44:55"

    def test_freshness_live_for_tag_seen_30_seconds_ago(self) -> None:
        """AssetTagSummary.freshness reflects gateway-now - last_seen_at."""
        from datetime import timedelta

        from src.core.asset_tags.constants import AssetTagFreshness

        now = datetime(2026, 5, 12, 12, 0, tzinfo=UTC)
        t = now - timedelta(seconds=30)
        registry = AssetTagRegistry()
        _populate_registry(registry, MAC_A, NODE_A, -50.0, t)
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=10,
            repo=_empty_repo(),
            now=now,
        )

        assert len(result.items) == 1
        assert result.items[0].freshness == AssetTagFreshness.LIVE

    def test_freshness_lost_for_tag_seen_two_hours_ago(self) -> None:
        from datetime import timedelta

        from src.core.asset_tags.constants import AssetTagFreshness

        now = datetime(2026, 5, 12, 12, 0, tzinfo=UTC)
        t = now - timedelta(hours=2)
        registry = AssetTagRegistry()
        _populate_registry(registry, MAC_B, NODE_A, -50.0, t)
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=10,
            repo=_empty_repo(),
            now=now,
        )

        assert len(result.items) == 1
        assert result.items[0].freshness == AssetTagFreshness.LOST


def _fake_commissioned_row(mac: str, type_: str, label: str | None) -> MagicMock:
    row = MagicMock()
    row.mac = mac
    row.type = type_
    row.label = label
    return row


class TestGetAssetTagsQueryCommissioningJoin:
    """Verify that get_asset_tags_query joins commissioning records from repo."""

    @pytest.mark.usefixtures("declared_tag_types")
    def test_commissioned_tag_carries_type_and_label(self) -> None:
        mac_int = 0x001122334455
        mac_str = "00:11:22:33:44:55"
        registry = AssetTagRegistry()
        _populate_registry(registry, mac_int, NODE_A, -50.0, _at(1_700_000_000.0))
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        repo = MagicMock()
        repo.list_all.return_value = [_fake_commissioned_row(mac_str, "survey", "Crew A")]

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=100,
            repo=repo,
            now=_at(1_700_000_000.0),
        )

        assert len(result.items) == 1
        item = result.items[0]
        assert item.commissioned_type == "survey"
        assert item.label == "Crew A"

    def test_a_type_no_pack_declares_reads_uncommissioned(self) -> None:
        """A row kept from a product whose packs declared the type: the tag shows, with no type."""
        mac_int = 0x001122334455
        mac_str = "00:11:22:33:44:55"
        registry = AssetTagRegistry()
        _populate_registry(registry, mac_int, NODE_A, -50.0, _at(1_700_000_000.0))
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])
        repo = MagicMock()
        repo.list_all.return_value = [_fake_commissioned_row(mac_str, "undeclared", "Crew A")]

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=100,
            repo=repo,
            now=_at(1_700_000_000.0),
        )

        assert [item.commissioned_type for item in result.items] == [None]
        assert result.items[0].label == "Crew A"

    def test_uncommissioned_tag_has_none_type_and_label(self) -> None:
        mac_int = 0x001122334455
        registry = AssetTagRegistry()
        _populate_registry(registry, mac_int, NODE_A, -50.0, _at(1_700_000_000.0))
        store = _StubStore([_commissioned(NODE_A, 1.0, 1.0)])

        repo = MagicMock()
        repo.list_all.return_value = []  # no commissioned rows

        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=100,
            repo=repo,
            now=_at(1_700_000_000.0),
        )

        assert result.items[0].commissioned_type is None
        assert result.items[0].label is None


class TestGetAssetTagsQuerySortParameter:
    """The ``sort``/``order`` pair, and the recency order it defaults to.

    Each case seeds the older tag with the alphabetically-lower MAC, so
    recency order and MAC order disagree and a passing assertion can only
    be produced by the sort actually being applied.
    """

    def _two_tags(self) -> tuple[AssetTagRegistry, _StubStore]:
        # Two constraints shape this fixture. A node's observation map
        # keeps only its latest poll, so each tag needs its own observer or
        # the first is pruned and every ordering assertion passes against a
        # one-row list. And the two tags must differ on every sortable
        # field: on a tie, a stable sort returns the same order ascending
        # and descending, which reads exactly like an ignored sort key.
        #
        #        MAC     seen     strongest RSSI   anchors
        #   A    00:..   older    -50.0            1
        #   B    aa:..   newer    -52.0            2
        registry = AssetTagRegistry()
        _populate_registry(registry, MAC_A, NODE_A, -50.0, _at(1_700_000_000.0))
        _populate_registry(registry, MAC_B, NODE_B, -55.0, _at(1_700_000_500.0))
        _populate_registry(registry, MAC_B, NODE_C, -52.0, _at(1_700_000_500.0))
        return registry, _StubStore(
            [
                _commissioned(NODE_A, 1.0, 1.0),
                _commissioned(NODE_B, 2.0, 2.0),
                _commissioned(NODE_C, 3.0, 3.0),
            ]
        )

    def _macs(self, **kwargs: object) -> list[str]:
        registry, store = self._two_tags()
        result = get_asset_tags_query(
            registry=registry,
            store=store,
            threshold_dbm=-60.0,
            offset=0,
            limit=25,
            repo=_empty_repo(),
            **kwargs,  # type: ignore[arg-type]
        )
        macs = [item.mac for item in result.items]
        assert len(macs) == 2, "fixture collapsed -- ordering assertions would be vacuous"
        return macs

    def test_no_sort_keeps_most_recent_first(self) -> None:
        assert self._macs()[0].endswith("ff")

    def test_sort_by_mac_ascending_overrides_recency(self) -> None:
        assert self._macs(sort="mac") == sorted(self._macs(sort="mac"))
        assert self._macs(sort="mac")[0].startswith("00")

    def test_sort_by_mac_descending_reverses(self) -> None:
        assert self._macs(sort="mac", order="desc")[0].endswith("ff")

    def test_sort_by_last_seen_ascending_puts_oldest_first(self) -> None:
        assert self._macs(sort="lastSeenAt")[0].startswith("00")

    def test_unknown_sort_key_falls_back_to_recency(self) -> None:
        assert self._macs(sort="nonsense")[0].endswith("ff")

    @pytest.mark.parametrize(
        "sort",
        ["mac", "lastSeenAt", "strongestRssiDbm", "observingNodeCount"],
    )
    def test_every_sortable_table_column_is_accepted(self, sort: str) -> None:
        """Each key here is a column header the operator can click.

        The keys are the response field names the table sends as
        ``sort=``; one missing from the query is a header that looks
        sortable and quietly returns the recency order instead. Asserting
        both directions differ is what proves the key was recognised --
        an unrecognised key returns the same recency order either way.
        """
        assert self._macs(sort=sort, order="asc") == list(reversed(self._macs(sort=sort, order="desc")))
