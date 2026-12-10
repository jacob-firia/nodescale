# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One rule decides whether an alarm is demanding attention.

Before this existed, twelve call sites answered "how many active alarms?" over
one registry using four different formulas, and three of them counted alarms
that had already returned to normal. The disagreement was visible in the
product: a device's roster row read ALARM while the device's own overview
card read NORMAL, at the same moment, from the same data.

The rule itself is small on purpose. Its value is that there is one of it.
"""

from __future__ import annotations

import pytest

from src.core.alarms.use_cases.alarm_domain import (
    count_annunciated,
    is_annunciated,
    is_annunciated_alarm,
)


@pytest.mark.unit
class TestIsAnnunciated:
    def test_a_live_unacknowledged_alarm_annunciates(self) -> None:
        assert is_annunciated(is_rtn=False, is_ack=False)

    def test_acknowledging_a_live_alarm_does_not_silence_it(self) -> None:
        """Ack changes how loudly a condition is presented, not whether it is real.

        This is what the device overview card already did before the rule
        existed, and the behaviour the rule generalises rather than replaces.
        """
        assert is_annunciated(is_rtn=True, is_ack=False) is False
        assert is_annunciated(is_rtn=False, is_ack=True)

    def test_a_returned_alarm_does_not_annunciate_whether_or_not_it_was_acked(self) -> None:
        """The case that went wrong: recovered, never acknowledged, still painted red."""
        assert is_annunciated(is_rtn=True, is_ack=False) is False
        assert is_annunciated(is_rtn=True, is_ack=True) is False


@pytest.mark.unit
class TestIsAnnunciatedAlarm:
    def test_reads_the_flags_off_an_alarm_dict(self) -> None:
        assert is_annunciated_alarm({"returned_to_normal": False, "acknowledged": False})
        assert not is_annunciated_alarm({"returned_to_normal": True, "acknowledged": False})

    def test_a_dict_missing_the_flags_is_treated_as_a_live_alarm(self) -> None:
        """Absent flags mean nothing has happened to the alarm yet.

        Defaulting the other way would silence an alarm because a field was
        missing, which is the failure mode worth avoiding in an alarm system.
        """
        assert is_annunciated_alarm({})

    def test_reads_the_flags_off_an_alarm_state_object(self) -> None:
        class _Alarm:
            returned_to_normal = True
            acknowledged = False

        assert not is_annunciated_alarm(_Alarm())


@pytest.mark.unit
class TestCountAnnunciated:
    def test_counts_only_the_alarms_that_are_demanding_attention(self) -> None:
        alarms = [
            {"returned_to_normal": False, "acknowledged": False},  # live, unacked
            {"returned_to_normal": False, "acknowledged": True},  # live, acked
            {"returned_to_normal": True, "acknowledged": False},  # recovered
            {"returned_to_normal": True, "acknowledged": True},  # recovered, acked
        ]
        assert count_annunciated(alarms) == 2

    def test_an_empty_registry_counts_zero(self) -> None:
        assert count_annunciated([]) == 0

    def test_accepts_a_dict_values_view(self) -> None:
        """The registry hands out `mgr.active_alarms.values()`, not a list."""

        class _Alarm:
            def __init__(self, *, rtn: bool) -> None:
                self.returned_to_normal = rtn
                self.acknowledged = False

        registry = {"a": _Alarm(rtn=False), "b": _Alarm(rtn=True)}
        assert count_annunciated(registry.values()) == 1
