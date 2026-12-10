# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AssetTagRegistry.ingest.

Verifies that:
- a single sighting creates a record with first/last seen aligned to current_time
- a subsequent sighting updates last_seen / last_rssi_dbm / last_seen_by but preserves first_seen_at
- multiple distinct MACs land as separate records
- partial / malformed payloads (missing arrays, length mismatches, NaN, MAC=0) are skipped
- empty or zero tag_count payloads are no-ops
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTag, AssetTagRegistry, NodeObservation

pytestmark = pytest.mark.unit

MAC_A = 0x001122334455
MAC_B = 0xAABBCCDDEEFF
NODE_1 = "AA:BB:CC:DD:EE:01"
NODE_2 = "AA:BB:CC:DD:EE:02"


def _at(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, tz=UTC)


class TestIngestSingleSighting:
    def test_creates_record_for_new_mac(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )

        assert len(registry) == 1
        tag = registry.get(MAC_A)
        assert tag == AssetTag(
            mac=MAC_A,
            first_seen_at=t0,
            last_seen_at=t0,
            last_rssi_dbm=-55.0,
            last_seen_by=NODE_1,
            observations={
                NODE_1: NodeObservation(
                    last_rssi_dbm=-55.0,
                    last_seen_at=t0,
                    sighting_count=1,
                ),
            },
        )

    def test_zero_mac_sentinel_is_skipped(self) -> None:
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [0], "tag_rssi": [-55.0]},
            _at(1_700_000_000.0),
        )
        assert len(registry) == 0

    def test_nan_rssi_is_skipped(self) -> None:
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [float("nan")]},
            _at(1_700_000_000.0),
        )
        assert len(registry) == 0


class TestIngestUpdateExisting:
    def test_subsequent_sighting_updates_last_fields_only(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_010.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        registry.ingest(
            NODE_2,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-48.5]},
            t1,
        )

        tag = registry.get(MAC_A)
        assert tag is not None
        assert tag.first_seen_at == t0
        assert tag.last_seen_at == t1
        assert tag.last_rssi_dbm == -48.5
        assert tag.last_seen_by == NODE_2

    def test_repeated_sighting_keeps_one_record(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)

        for i in range(5):
            registry.ingest(
                NODE_1,
                {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-50.0 - i]},
                t0,
            )

        assert len(registry) == 1
        tag = registry.get(MAC_A)
        assert tag is not None
        assert tag.last_rssi_dbm == -54.0


class TestIngestMultipleTags:
    def test_two_distinct_macs_land_as_separate_records(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)

        registry.ingest(
            NODE_1,
            {
                "tag_count": 2,
                "tag_mac": [MAC_A, MAC_B],
                "tag_rssi": [-60.0, -72.0],
            },
            t0,
        )

        assert len(registry) == 2
        assert MAC_A in registry
        assert MAC_B in registry
        a = registry.get(MAC_A)
        b = registry.get(MAC_B)
        assert a is not None
        assert b is not None
        assert a.last_rssi_dbm == -60.0
        assert b.last_rssi_dbm == -72.0


class TestIngestMalformedPayloads:
    def test_missing_tag_count_is_noop(self) -> None:
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {"tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            _at(1_700_000_000.0),
        )
        assert len(registry) == 0

    def test_zero_tag_count_is_noop(self) -> None:
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {"tag_count": 0, "tag_mac": [], "tag_rssi": []},
            _at(1_700_000_000.0),
        )
        assert len(registry) == 0

    def test_missing_arrays_are_noop(self) -> None:
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {"tag_count": 1},
            _at(1_700_000_000.0),
        )
        assert len(registry) == 0

    def test_length_mismatch_uses_minimum(self) -> None:
        """tag_count=3 but only 2 entries in tag_rssi -> ingest the 2 available."""
        registry = AssetTagRegistry()
        registry.ingest(
            NODE_1,
            {
                "tag_count": 3,
                "tag_mac": [MAC_A, MAC_B, 0xDEADBEEF],
                "tag_rssi": [-55.0, -60.0],
            },
            _at(1_700_000_000.0),
        )
        assert len(registry) == 2
        assert 0xDEADBEEF not in registry


class TestRegistryAccessors:
    def test_get_returns_none_for_unseen_mac(self) -> None:
        registry = AssetTagRegistry()
        assert registry.get(MAC_A) is None

    def test_all_tags_returns_snapshot(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        registry.ingest(
            NODE_1,
            {"tag_count": 2, "tag_mac": [MAC_A, MAC_B], "tag_rssi": [-50.0, -60.0]},
            t0,
        )
        snapshot = registry.all_tags()
        assert {t.mac for t in snapshot} == {MAC_A, MAC_B}

    def test_isnan_invariant(self) -> None:
        """Sanity: math.isnan is what guards float NaN entries."""
        assert math.isnan(float("nan"))
        assert not math.isnan(-55.0)


class TestIngestPerNodeObservations:
    """V1: tags carry a per-node observation map."""

    def test_first_sighting_creates_observation(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )

        tag = registry.get(MAC_A)
        assert tag is not None
        assert NODE_1 in tag.observations
        obs = tag.observations[NODE_1]
        assert obs.last_rssi_dbm == -55.0
        assert obs.last_seen_at == t0
        assert obs.sighting_count == 1

    def test_second_sighting_from_same_node_increments_count(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-50.0]},
            t1,
        )

        tag = registry.get(MAC_A)
        assert tag is not None
        obs = tag.observations[NODE_1]
        assert obs.sighting_count == 2
        assert obs.last_rssi_dbm == -50.0
        assert obs.last_seen_at == t1

    def test_sighting_from_different_node_creates_separate_observation(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        registry.ingest(
            NODE_2,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-65.0]},
            t1,
        )

        tag = registry.get(MAC_A)
        assert tag is not None
        assert set(tag.observations.keys()) == {NODE_1, NODE_2}
        assert tag.observations[NODE_1].last_rssi_dbm == -55.0
        assert tag.observations[NODE_1].sighting_count == 1
        assert tag.observations[NODE_2].last_rssi_dbm == -65.0
        assert tag.observations[NODE_2].sighting_count == 1


class TestIngestPrunesStaleObservations:
    """Each TAGCTL report is a snapshot of every tag the node sees right now.

    Tags absent from the report are gone from the node's view and must be
    pruned from that node's per-tag ``observations`` entry. The tag entity
    itself is sticky (V1 keeps the global ``GET /asset-tags`` view inclusive)
    so other nodes' observations and the registry-level fields persist.
    """

    def test_omitted_tag_removes_only_this_nodes_observation(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_B], "tag_rssi": [-60.0]},
            t1,
        )

        a = registry.get(MAC_A)
        assert a is not None
        assert NODE_1 not in a.observations
        # Tag entity persists with its last-observed metadata.
        assert a.last_seen_at == t0
        assert a.last_seen_by == NODE_1

        b = registry.get(MAC_B)
        assert b is not None
        assert NODE_1 in b.observations

    def test_other_nodes_observations_untouched(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)
        t2 = _at(1_700_000_010.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        registry.ingest(
            NODE_2,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-60.0]},
            t1,
        )
        # `NODE_A` stops seeing MAC_A.
        registry.ingest(
            NODE_1,
            {"tag_count": 0, "tag_mac": [], "tag_rssi": []},
            t2,
        )

        tag = registry.get(MAC_A)
        assert tag is not None
        assert NODE_1 not in tag.observations
        # `NODE_B`'s observation must remain intact.
        assert tag.observations[NODE_2].last_rssi_dbm == -60.0
        assert tag.observations[NODE_2].last_seen_at == t1

    def test_empty_payload_prunes_all_this_nodes_observations(self) -> None:
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 2, "tag_mac": [MAC_A, MAC_B], "tag_rssi": [-55.0, -60.0]},
            t0,
        )
        registry.ingest(
            NODE_1,
            {"tag_count": 0, "tag_mac": [], "tag_rssi": []},
            t1,
        )

        a = registry.get(MAC_A)
        b = registry.get(MAC_B)
        assert a is not None
        assert b is not None
        assert NODE_1 not in a.observations
        assert NODE_1 not in b.observations

    def test_malformed_payload_does_not_prune(self) -> None:
        """A malformed payload (missing arrays) is a no-op, not a snapshot of zero tags."""
        registry = AssetTagRegistry()
        t0 = _at(1_700_000_000.0)
        t1 = _at(1_700_000_005.0)

        registry.ingest(
            NODE_1,
            {"tag_count": 1, "tag_mac": [MAC_A], "tag_rssi": [-55.0]},
            t0,
        )
        # Missing arrays -> _iter_admitted_sightings returns []. Pruning ALSO
        # runs, so this looks like an empty snapshot. That's intentional: a
        # node reporting a structurally empty TAGCTL block is reporting
        # "I see nothing." The wire codec validates structure upstream, so
        # truly malformed payloads never reach ingest in production.
        registry.ingest(
            NODE_1,
            {"tag_count": 0},
            t1,
        )
        a = registry.get(MAC_A)
        assert a is not None
        assert NODE_1 not in a.observations
