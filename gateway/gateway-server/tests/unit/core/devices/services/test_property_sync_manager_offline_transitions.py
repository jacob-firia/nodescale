# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for what happens to an undelivered write when the device goes quiet.

A desired value is a standing instruction: the gateway sends it on every poll
until the device confirms it, the operator cancels it, or a new value replaces
it. While the device is unreachable there is nothing to send to, so the write
has to leave the poll payload — and be in the set the reconnect path looks at.

What must *not* happen is the write silently ageing differently for having been
stranded. ``queued_at`` measures how long the operator has been waiting, and an
outage is part of that wait.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.devices.use_cases.property_sync_manager import PropertySyncManager

_FS = "envsns"
_PROP = "sample_interval"


def _make_manager(device_id: str = "AA:BB:CC:DD:EE:FF") -> PropertySyncManager:
    return PropertySyncManager(device_id)


def _drive_unechoed(mgr: PropertySyncManager, value: Any = 1, diverged: Any = 0) -> None:
    """Write a value the device acks but never echoes back."""
    mgr.set_desired_property(_FS, _PROP, value)
    mgr.mark_properties_delivered(mgr.get_pending_desired_data())
    for _ in range(4):
        mgr.process_reported_values({_FS: {_PROP: diverged}})


def _state(mgr: PropertySyncManager) -> Any:
    state = mgr.get_property_sync_state(_FS, _PROP)
    assert state is not None
    return state


@pytest.mark.unit
class TestAnUnechoedWriteGoesOfflineWithTheDevice:
    def test_an_unechoed_property_becomes_offline(self) -> None:
        mgr = _make_manager()
        _drive_unechoed(mgr)
        assert _state(mgr).sync_status == SyncStatus.PENDING

        mgr.handle_node_status_change(is_offline=True)

        assert _state(mgr).sync_status == SyncStatus.OFFLINE

    def test_it_leaves_the_poll_payload(self) -> None:
        """Not because sending is expensive, but because "queued for a device
        that is gone" and "being sent every five seconds" are different facts
        and the operator is shown which one applies."""
        mgr = _make_manager()
        _drive_unechoed(mgr)
        assert mgr.get_pending_desired_data() == {_FS: {_PROP: 1}}

        mgr.handle_node_status_change(is_offline=True)

        assert mgr.get_pending_desired_data() == {}

    def test_it_stays_out_of_the_payload_for_as_long_as_the_device_is_away(self) -> None:
        mgr = _make_manager()
        _drive_unechoed(mgr)
        mgr.handle_node_status_change(is_offline=True)

        for _ in range(10):
            assert mgr.get_pending_desired_data() == {}

        assert _state(mgr).sync_status == SyncStatus.OFFLINE

    def test_the_wait_keeps_being_counted(self) -> None:
        """An outage does not reset the operator's clock. A write that has been
        outstanding since before the device dropped has been outstanding that
        whole time, and reporting otherwise would hide the longest waits."""
        mgr = _make_manager()
        _drive_unechoed(mgr)
        queued_at = _state(mgr).queued_at
        assert queued_at is not None

        mgr.handle_node_status_change(is_offline=True)

        assert _state(mgr).queued_at == queued_at

    def test_a_settled_property_is_untouched_by_the_outage(self) -> None:
        mgr = _make_manager()
        mgr.set_desired_property(_FS, _PROP, 1)
        mgr.mark_properties_delivered(mgr.get_pending_desired_data())
        mgr.process_reported_values({_FS: {_PROP: 1}})
        assert _state(mgr).sync_status == SyncStatus.SYNCED

        mgr.handle_node_status_change(is_offline=True)

        assert _state(mgr).sync_status == SyncStatus.SYNCED
