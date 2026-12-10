# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the retry kick — restarting delivery when a device returns.

The moment a device is reachable again, the very next poll should carry any
undelivered write. The two things that can tell us a device is back — a status
transition and a rejoin datagram — both arrive here.

Since an unconverged value now rides every poll on its own, the kick has exactly
one job left: bring OFFLINE entries back to PENDING so they are in the poll
payload again. There is no backoff to cut short and no attempt ladder to reset.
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


def _drive_unconverged(mgr: PropertySyncManager, value: Any = 1, diverged: Any = 0) -> None:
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
class TestKickRetries:
    def test_reconnect_re_queues_an_offline_write(self) -> None:
        mgr = _make_manager()
        mgr.handle_node_status_change(is_offline=True)
        mgr.set_desired_property(_FS, _PROP, 1)
        assert _state(mgr).sync_status == SyncStatus.OFFLINE

        assert mgr.kick_retries(reason="test") == 1

        assert _state(mgr).sync_status == SyncStatus.PENDING

    def test_an_unconverged_write_never_left_the_poll_payload(self) -> None:
        """Nothing to kick: it was already going out on every poll.

        An unconfirmed write is never parked behind a backoff deadline: the only
        state the kick moves is OFFLINE, and a device that is answering has
        nothing parked.
        """
        mgr = _make_manager()
        _drive_unconverged(mgr)
        assert _state(mgr).sync_status == SyncStatus.PENDING
        assert mgr.get_pending_desired_data() == {_FS: {_PROP: 1}}

        assert mgr.kick_retries(reason="test") == 0

        assert mgr.get_pending_desired_data() == {_FS: {_PROP: 1}}

    def test_the_kicked_write_rides_the_very_next_poll(self) -> None:
        mgr = _make_manager()
        mgr.handle_node_status_change(is_offline=True)
        mgr.set_desired_property(_FS, _PROP, 1)

        mgr.kick_retries(reason="test")

        assert mgr.get_pending_desired_data() == {_FS: {_PROP: 1}}

    def test_the_age_of_the_write_survives_the_kick(self) -> None:
        """An operator reads this as "pending for 20 minutes", so it must not
        restart at the reconnect — that would report the outage as the write's
        age and make a long-stranded write look brand new."""
        mgr = _make_manager()
        mgr.handle_node_status_change(is_offline=True)
        mgr.set_desired_property(_FS, _PROP, 1)
        queued_at = _state(mgr).queued_at
        assert queued_at is not None

        mgr.kick_retries(reason="test")

        assert _state(mgr).queued_at == queued_at

    def test_a_second_kick_is_a_no_op(self) -> None:
        """Both doorbells — the status transition and the rejoin datagram —
        call this, and both firing for one reconnect is the normal case."""
        mgr = _make_manager()
        mgr.handle_node_status_change(is_offline=True)
        mgr.set_desired_property(_FS, _PROP, 1)

        assert mgr.kick_retries(reason="first") == 1
        assert mgr.kick_retries(reason="second") == 0

        assert _state(mgr).sync_status == SyncStatus.PENDING

    def test_settled_properties_are_left_alone(self) -> None:
        mgr = _make_manager()
        mgr.set_desired_property(_FS, _PROP, 1)
        mgr.mark_properties_delivered(mgr.get_pending_desired_data())
        mgr.process_reported_values({_FS: {_PROP: 1}})
        assert _state(mgr).sync_status == SyncStatus.SYNCED

        assert mgr.kick_retries(reason="test") == 0
        assert _state(mgr).sync_status == SyncStatus.SYNCED

    def test_the_online_transition_kicks(self) -> None:
        """The status-transition doorbell, end to end through the PSM."""
        mgr = _make_manager()
        mgr.set_desired_property(_FS, _PROP, 1)
        mgr.handle_node_status_change(is_offline=True)
        assert _state(mgr).sync_status == SyncStatus.OFFLINE

        mgr.handle_node_status_change(is_offline=False)

        assert _state(mgr).sync_status == SyncStatus.PENDING
