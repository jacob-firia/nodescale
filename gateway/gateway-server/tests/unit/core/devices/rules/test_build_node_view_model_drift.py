# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the unconfirmed-write list in the NodeViewModel builder.

``_collect_drift_alarms`` is a pure helper — fully exercisable from hand-built
PropertySyncState instances, no I/O and no mocking.

A write is either echoed or it is not; there is no separate "unconfirmed long
enough to worry about" state. So the condition here is simply *pending, with a
start time* — and the judgement about how
long is too long is made server-side, where the poll interval and the device's
reachability are both known.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.core.devices.rules.build_node_view_model import _collect_drift_alarms
from src.core.devices.use_cases.commands.commands_domain import (
    PropertySyncState,
    SyncStatus,
)
from src.core.shared.clock import epoch
from src.mesh.feature_encoder import PropAccess


def _make_state(
    status: SyncStatus,
    desired: int = 1,
    *,
    queued: bool = True,
) -> PropertySyncState:
    """Build a PropertySyncState as the sync manager would leave it."""
    return PropertySyncState(
        desired=desired,
        sync_status=status,
        access=PropAccess.RW_NV,
        queued_at=epoch() if queued else None,
    )


def _node_reporting(feature_data: dict[str, dict[str, object]]) -> object:
    """A stand-in Node exposing only what the helper reads: get_feature_data."""

    class _Node:
        def get_feature_data(self, feature_name: str) -> dict[str, object] | None:
            data = feature_data.get(feature_name)
            return dict(data) if data is not None else None

    return _Node()


@pytest.mark.unit
class TestCollectDriftAlarms:
    """_collect_drift_alarms lists every write the device has not echoed."""

    # ------------------------------------------------------------------
    # Empty / no-alarm cases
    # ------------------------------------------------------------------

    def test_none_sync_states_returns_empty(self) -> None:
        assert _collect_drift_alarms(None) == []

    def test_empty_sync_states_returns_empty(self) -> None:
        assert _collect_drift_alarms({}) == []

    def test_empty_feature_set_props_returns_empty(self) -> None:
        assert _collect_drift_alarms({"envsns": {}}) == []

    def test_synced_not_included(self) -> None:
        """A confirmed property has nothing outstanding."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.SYNCED)}}
        assert _collect_drift_alarms(sync_states) == []

    def test_offline_not_included(self) -> None:
        """Queued for an absent device is a different fact, shown differently.

        Nothing is being attempted, so presenting it beside writes the device is
        actively refusing would blame the wrong thing.
        """
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.OFFLINE)}}
        assert _collect_drift_alarms(sync_states) == []

    def test_error_not_included(self) -> None:
        """A one-shot that already got its verdict is resolved, not waiting."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.ERROR)}}
        assert _collect_drift_alarms(sync_states) == []

    # ------------------------------------------------------------------
    # Pending
    # ------------------------------------------------------------------

    def test_pending_included(self) -> None:
        """A write the device has not echoed produces one entry."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING)}}
        alarms = _collect_drift_alarms(sync_states)
        assert len(alarms) == 1

    def test_pending_prop_key_is_qualified(self) -> None:
        """prop_key is in 'feature_set.prop_name' format."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING)}}
        alarms = _collect_drift_alarms(sync_states)
        assert alarms[0].prop_key == "envsns.sample_interval"

    def test_pending_desired_value_preserved(self) -> None:
        """desired_value from PropertySyncState.desired is passed through."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING, desired=42)}}
        alarms = _collect_drift_alarms(sync_states)
        assert alarms[0].desired_value == 42

    def test_last_reported_value_comes_from_the_node(self) -> None:
        """"This has not converged" without "and here is what it
        actually holds" leaves out the first thing anyone asks. The reported
        value is not in the PSM, but it *is* in the Node the builder is handed."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING, desired=42)}}
        alarms = _collect_drift_alarms(sync_states, _node_reporting({"envsns": {"sample_interval": 7}}))
        assert alarms[0].desired_value == 42
        assert alarms[0].last_reported_value == 7

    def test_last_reported_value_is_none_when_never_reported(self) -> None:
        """A property the device has never sent has no reported value, and null
        is the honest answer — distinct from a value that happens to be falsy."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING)}}
        alarms = _collect_drift_alarms(sync_states, _node_reporting({"envsns": {}}))
        assert alarms[0].last_reported_value is None

    def test_falsy_reported_value_survives(self) -> None:
        """Guards the obvious regression: `or None` instead of `.get()` would
        turn a reported 0 or False back into "we did not look"."""
        sync_states = {"pwr": {"enChg": _make_state(SyncStatus.PENDING, desired=1)}}
        alarms = _collect_drift_alarms(sync_states, _node_reporting({"pwr": {"enChg": False}}))
        assert alarms[0].last_reported_value is False

    def test_no_node_still_builds_the_entry(self) -> None:
        """The node is optional so the helper stays callable standalone; without
        it the reported value is simply unknown."""
        sync_states = {"envsns": {"sample_interval": _make_state(SyncStatus.PENDING)}}
        alarms = _collect_drift_alarms(sync_states)
        assert len(alarms) == 1
        assert alarms[0].last_reported_value is None

    def test_pending_since_comes_from_queued_at(self) -> None:
        """The clock the operator reads is when the write was accepted.

        Not when it was last re-sent: it goes out on every poll, so "last sent"
        would always be a few seconds ago no matter how long it had been stuck.
        """
        state = _make_state(SyncStatus.PENDING)
        state.queued_at = 1_786_647_600.0
        alarms = _collect_drift_alarms({"envsns": {"sample_interval": state}})
        assert alarms[0].pending_since_iso == datetime.fromtimestamp(1_786_647_600.0, tz=UTC)

    # ------------------------------------------------------------------
    # Guard: missing queued_at
    # ------------------------------------------------------------------

    def test_pending_without_a_start_time_is_skipped(self) -> None:
        """Defensive: an entry with no start time has no age to report, and an
        age is the only thing this list is for."""
        state = _make_state(SyncStatus.PENDING, queued=False)
        assert state.queued_at is None

        assert _collect_drift_alarms({"envsns": {"sample_interval": state}}) == []

    # ------------------------------------------------------------------
    # Multiple properties / feature sets
    # ------------------------------------------------------------------

    def test_mix_classified_correctly(self) -> None:
        sync_states = {
            "envsns": {
                "sample_interval": _make_state(SyncStatus.PENDING),
                "temp_high": _make_state(SyncStatus.SYNCED),
                "hum_high": _make_state(SyncStatus.PENDING),
            }
        }
        alarms = _collect_drift_alarms(sync_states)
        assert len(alarms) == 2
        keys = {a.prop_key for a in alarms}
        assert keys == {"envsns.sample_interval", "envsns.hum_high"}

    def test_multiple_feature_sets_collected(self) -> None:
        sync_states = {
            "envsns": {"sample_interval": _make_state(SyncStatus.PENDING)},
            "pwr": {"iChgSet": _make_state(SyncStatus.PENDING)},
        }
        alarms = _collect_drift_alarms(sync_states)
        assert len(alarms) == 2
        keys = {a.prop_key for a in alarms}
        assert "envsns.sample_interval" in keys
        assert "pwr.iChgSet" in keys
