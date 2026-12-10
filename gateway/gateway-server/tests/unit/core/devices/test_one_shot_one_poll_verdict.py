# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One poll, thumbs up or thumbs down.

A one-shot is a statement about the present tense. The operator is standing at
the row with a finger on a button, and the only two answers worth giving them
are "it happened" and "it didn't". Anything in between — still trying, queued,
we'll let you know — is the answer that sent someone walking down a row of
units looking for a light that came on somewhere else, minutes later.

Before this rule the gateway waited for the node itself to be declared OFFLINE,
which takes several consecutive missed polls. These tests pin the verdict to a
single missed poll instead, and pin that a standing setting is untouched by it.
"""

from __future__ import annotations

import pytest

from src.core.devices.use_cases.commands.commands_domain import (
    ONE_SHOT_UNDELIVERED_MESSAGE,
    SyncStatus,
)
from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

DEVICE = "AA:BB:CC:DD:EE:FF"

_ONE_SHOT = (NODE_SET, "do_id")
_SETTING = ("envsns", "sample_interval")


def _manager() -> PropertySyncManager:
    return PropertySyncManager(DEVICE)


class TestAMissedPollIsAVerdict:
    def test_a_one_shot_in_flight_fails_on_the_very_first_missed_poll(self) -> None:
        """Whether or not it made it onto the wire, the answer is the same.

        The device it was sent to — or was about to be sent to — is the one
        that just failed to answer. Carrying it to a later poll is the parked
        one-shot this rule forbids, and "still trying" is the answer that sends
        someone walking down a row looking for a light.
        """
        psm = _manager()
        state = psm.set_desired_property(*_ONE_SHOT, True)
        assert state.sync_status == SyncStatus.PENDING

        failed = psm.fail_one_shots_after_missed_poll()

        assert failed == 1
        assert state.sync_status == SyncStatus.ERROR
        assert state.error_message == ONE_SHOT_UNDELIVERED_MESSAGE

    def test_the_operator_does_not_wait_for_the_node_to_be_called_offline(self) -> None:
        """The failure this rule exists to prevent.

        A node needs several consecutive missed polls before its status flips.
        The verdict must not wait for that — no offline transition happens here
        at all, and the write is still resolved.
        """
        psm = _manager()
        state = psm.set_desired_property(*_ONE_SHOT, True)

        psm.fail_one_shots_after_missed_poll()

        assert psm._is_offline is False, "no offline transition was involved"
        assert state.sync_status == SyncStatus.ERROR


class TestWhatAMissedPollDoesNotTouch:
    def test_a_standing_setting_keeps_waiting(self) -> None:
        """ "Back-tracking is on" survives a missed poll; it is still wanted.

        This is the whole asymmetry between the two paths: the setting rides
        the next poll unchanged, where the one-shot beside it gets a verdict.
        """
        psm = _manager()
        state = psm.set_desired_property(*_SETTING, 1)

        assert psm.fail_one_shots_after_missed_poll() == 0
        assert state.sync_status == SyncStatus.PENDING

    def test_an_already_delivered_one_shot_is_left_alone(self) -> None:
        """A later missed poll cannot retroactively fail a delivered command."""
        psm = _manager()
        state = psm.set_desired_property(*_ONE_SHOT, True)
        state.mark_synced()

        assert psm.fail_one_shots_after_missed_poll() == 0
        assert state.sync_status == SyncStatus.SYNCED

    def test_a_second_missed_poll_does_not_report_the_same_failure_again(self) -> None:
        """Idempotent: the gateway calls this on every failed poll.

        A device that stays dark would otherwise emit one error event per poll
        for a write that was already resolved, burying the log under the
        condition it exists to make visible.
        """
        psm = _manager()
        state = psm.set_desired_property(*_ONE_SHOT, True)

        assert psm.fail_one_shots_after_missed_poll() == 1
        assert psm.fail_one_shots_after_missed_poll() == 0
        assert state.sync_status == SyncStatus.ERROR

    def test_nothing_in_flight_is_a_quiet_no_op(self) -> None:
        assert _manager().fail_one_shots_after_missed_poll() == 0
