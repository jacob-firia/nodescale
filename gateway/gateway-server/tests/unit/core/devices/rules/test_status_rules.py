# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for compute_node_status."""

import pytest

from src.core.alarms.use_cases.alarm_domain import (
    compute_node_status as alarm_domain_compute_node_status,
)
from src.core.devices.rules.status_rules import compute_node_status


@pytest.mark.unit
class TestComputeNodeStatus:
    def test_active_unacknowledged_returns_alarm(self) -> None:
        assert compute_node_status({"active_unacknowledged": 1}) == "alarm"

    def test_active_unacknowledged_beats_rtn(self) -> None:
        result = compute_node_status({"active_unacknowledged": 1, "rtn": 2})
        assert result == "alarm"

    def test_only_recovered_alarms_read_normal(self) -> None:
        """A recovered alarm is a record, not a state to report on a roster."""
        assert compute_node_status({"rtn": 1}) == "normal"

    def test_an_acknowledged_live_alarm_outranks_a_recovered_one(self) -> None:
        result = compute_node_status({"rtn": 1, "active_acknowledged": 1})
        assert result == "acknowledged"

    def test_active_acknowledged_returns_acknowledged(self) -> None:
        result = compute_node_status({"active_acknowledged": 1})
        assert result == "acknowledged"

    def test_all_zero_returns_normal(self) -> None:
        result = compute_node_status({"active_unacknowledged": 0, "rtn": 0, "active_acknowledged": 0})
        assert result == "normal"

    def test_empty_dict_returns_normal(self) -> None:
        assert compute_node_status({}) == "normal"

    def test_missing_keys_treated_as_zero(self) -> None:
        assert compute_node_status({"total": 5}) == "normal"


@pytest.mark.unit
class TestSensorsAllOffline:
    """A station with no working sensors reads alarm regardless of counts."""

    def test_no_alarms_but_sensors_dead_is_alarm(self) -> None:
        assert compute_node_status({}, sensors_all_offline=True) == "alarm"

    def test_outranks_rtn(self) -> None:
        # Dead sensors are an alarm even when the only alarm records are old
        # while every sensor it owns is dead.
        assert compute_node_status({"rtn": 2}, sensors_all_offline=True) == "alarm"

    def test_outranks_acknowledged(self) -> None:
        result = compute_node_status({"active_acknowledged": 1}, sensors_all_offline=True)
        assert result == "alarm"

    def test_default_leaves_every_other_device_unchanged(self) -> None:
        for counts in (
            {},
            {"active_unacknowledged": 1},
            {"rtn": 1},
            {"active_acknowledged": 1},
        ):
            assert compute_node_status(counts) == compute_node_status(counts, sensors_all_offline=False)


@pytest.mark.unit
class TestAlarmDomainDelegates:
    """``alarm_domain.compute_node_status`` is the name three call sites
    import; it must stay the same function, not a second copy that can drift.
    """

    def test_same_answer_for_every_shape(self) -> None:
        for counts in (
            {},
            {"active_unacknowledged": 1},
            {"rtn": 1},
            {"active_acknowledged": 1},
            {"active_unacknowledged": 1, "rtn": 1, "active_acknowledged": 1},
        ):
            for dead in (False, True):
                assert alarm_domain_compute_node_status(
                    counts, sensors_all_offline=dead
                ) == compute_node_status(counts, sensors_all_offline=dead)

    def test_alarm_domain_reads_all_sensors_offline_as_alarm(self) -> None:
        assert alarm_domain_compute_node_status({}, sensors_all_offline=True) == "alarm"


@pytest.mark.unit
class TestSetupRung:
    """The string rule's Setup rung, in the same place as the typed rule's."""

    def test_an_unfinished_node_with_no_alarm_reads_pending(self) -> None:
        assert compute_node_status({}, setup_incomplete=True) == "pending"

    def test_alarms_and_dead_sensors_outrank_setup(self) -> None:
        assert compute_node_status({"active_unacknowledged": 1}, setup_incomplete=True) == "alarm"
        assert compute_node_status({"active_acknowledged": 1}, setup_incomplete=True) == "acknowledged"
        assert compute_node_status({}, sensors_all_offline=True, setup_incomplete=True) == "alarm"

    def test_a_finished_node_reads_normal(self) -> None:
        assert compute_node_status({}, setup_incomplete=False) == "normal"
        assert compute_node_status({}) == "normal"

    def test_alarm_domain_passes_the_flag_through(self) -> None:
        assert alarm_domain_compute_node_status({}, setup_incomplete=True) == "pending"
