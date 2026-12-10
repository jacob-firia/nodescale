# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for compute_node_status priority chain."""

import pytest

from src.core.devices import (
    Acknowledged,
    Alarm,
    Offline,
    Online,
    Pending,
)
from src.core.devices.rules.compute_node_status import compute_node_status

pytestmark = pytest.mark.unit


class TestComputeNodeStatus:
    """Tests for compute_node_status priority chain."""

    def test_offline_returns_offline(self) -> None:
        result = compute_node_status(
            is_online=False,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=False,
        )
        assert isinstance(result, Offline)

    def test_offline_with_alarms_still_returns_offline(self) -> None:
        """Offline takes priority over all alarm states."""
        result = compute_node_status(
            is_online=False,
            active_unacknowledged=5,
            active_acknowledged=3,
            rtn=2,
            sensors_all_offline=False,
        )
        assert isinstance(result, Offline)

    def test_online_with_unacked_alarms_returns_alarm(self) -> None:
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=2,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=False,
        )
        assert isinstance(result, Alarm)

    def test_online_with_acked_alarms_returns_acknowledged(self) -> None:
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=3,
            rtn=0,
            sensors_all_offline=False,
        )
        assert isinstance(result, Acknowledged)

    def test_online_with_only_recovered_alarms_reads_normal(self) -> None:
        """The alarm ended. The record of it lives on the device's own pages."""
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=1,
            sensors_all_offline=False,
        )
        assert isinstance(result, Online)

    def test_online_no_alarms_returns_online(self) -> None:
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=False,
        )
        assert isinstance(result, Online)

    def test_unacked_takes_priority_over_acked(self) -> None:
        """When both unacked and acked alarms exist, unacked wins."""
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=1,
            active_acknowledged=5,
            rtn=0,
            sensors_all_offline=False,
        )
        assert isinstance(result, Alarm)

    def test_acked_takes_priority_over_rtn(self) -> None:
        """An acknowledged live alarm still outranks a recovered one.

        Neither status rule (this one and its sibling in status_rules.py) has a
        returned-to-normal rung, so the two cannot order this pair differently.
        """
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=1,
            rtn=3,
            sensors_all_offline=False,
        )
        assert isinstance(result, Acknowledged)


class TestSensorsAllOffline:
    """A station whose sensors are all dead must not read Normal.

    Every case above passes False, which is what most kinds pass; these are
    the additions for a kind whose status rests on its sensors.
    """

    def test_all_sensors_offline_with_no_alarms_is_not_online(self) -> None:
        """The literal field case: sensors dead, alarm bits clear."""
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=True,
        )
        assert not isinstance(result, Online)
        assert isinstance(result, Alarm)

    def test_offline_still_wins(self) -> None:
        """A device nobody can reach is offline, whatever its last reading said."""
        result = compute_node_status(
            is_online=False,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=True,
        )
        assert isinstance(result, Offline)

    def test_unacked_alarm_still_reads_alarm(self) -> None:
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=2,
            active_acknowledged=0,
            rtn=0,
            sensors_all_offline=True,
        )
        assert isinstance(result, Alarm)

    def test_outranks_acknowledged(self) -> None:
        """An acked alarm must not let a sensor-dead station read Acknowledged.

        Acknowledged means an operator has seen and accepted the condition.
        Nobody has accepted this one — it was never raised.
        """
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=3,
            rtn=0,
            sensors_all_offline=True,
        )
        assert isinstance(result, Alarm)

    def test_outranks_returned_to_normal(self) -> None:
        result = compute_node_status(
            is_online=True,
            active_unacknowledged=0,
            active_acknowledged=0,
            rtn=2,
            sensors_all_offline=True,
        )
        assert isinstance(result, Alarm)

    def test_false_leaves_every_other_state_untouched(self) -> None:
        """With ``sensors_all_offline`` False, a device keeps exactly the status it had without it."""
        expected = {
            (0, 0, 0): Online,
            (1, 0, 0): Alarm,
            (0, 1, 0): Acknowledged,
            # A device whose only alarms have returned to normal is not in a
            # state an operator needs to act on; the record stays on its pages.
            (0, 0, 1): Online,
        }
        for (unack, ack, rtn), variant in expected.items():
            result = compute_node_status(
                is_online=True,
                active_unacknowledged=unack,
                active_acknowledged=ack,
                rtn=rtn,
                sensors_all_offline=False,
            )
            assert isinstance(result, variant), f"{(unack, ack, rtn)} → {type(result).__name__}"

    def test_the_flag_cannot_be_omitted(self) -> None:
        """No default, on purpose.

        Status is derived at six sites in this codebase, and a dead station
        reading Normal is what happens when one of them ignores a signal the
        others use. A default
        would let a seventh be added — or an existing one missed during a
        refactor — with no symptom until an operator reads a dead station as
        Normal on a running site. This test is the guard on that decision, not on
        the behaviour.
        """
        with pytest.raises(TypeError, match="sensors_all_offline"):
            compute_node_status(  # type: ignore[call-arg]
                is_online=True,
                active_unacknowledged=0,
                active_acknowledged=0,
                rtn=0,
            )


class TestSetupRung:
    """The Setup rung: a product that turns on the setup status option reads a node whose
    commissioning checklist is incomplete as Pending, between Acknowledged and Online."""

    @staticmethod
    def _status(*, online: bool = True, unack: int = 0, ack: int = 0, dead: bool = False, setup: bool):  # type: ignore[no-untyped-def]
        return compute_node_status(
            is_online=online,
            active_unacknowledged=unack,
            active_acknowledged=ack,
            rtn=0,
            sensors_all_offline=dead,
            setup_incomplete=setup,
        )

    def test_an_online_unfinished_node_with_no_alarm_is_pending(self) -> None:
        assert isinstance(self._status(setup=True), Pending)

    def test_a_finished_node_is_online(self) -> None:
        assert isinstance(self._status(setup=False), Online)

    def test_offline_outranks_setup(self) -> None:
        assert isinstance(self._status(online=False, setup=True), Offline)

    def test_an_alarm_outranks_setup(self) -> None:
        assert isinstance(self._status(unack=1, setup=True), Alarm)

    def test_dead_sensors_outrank_setup(self) -> None:
        assert isinstance(self._status(dead=True, setup=True), Alarm)

    def test_an_acknowledged_alarm_outranks_setup(self) -> None:
        assert isinstance(self._status(ack=1, setup=True), Acknowledged)

    def test_without_the_option_a_node_never_reads_pending(self) -> None:
        """A product that does not turn the option on never passes the flag, so every
        status it derives is the one it derived before the rung existed."""
        for online in (True, False):
            for unack in (0, 1):
                for ack in (0, 1):
                    result = compute_node_status(
                        is_online=online,
                        active_unacknowledged=unack,
                        active_acknowledged=ack,
                        rtn=0,
                        sensors_all_offline=False,
                    )
                    assert not isinstance(result, Pending)
