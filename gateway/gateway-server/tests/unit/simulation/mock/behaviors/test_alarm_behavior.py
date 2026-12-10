# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for AlarmBehavior: RTN persistence and ack semantics."""

from __future__ import annotations

import pytest

from src.simulation.mock.behaviors.alarm import AlarmBehavior


@pytest.mark.unit
class TestAlarmBehaviorRtnPersistence:
    """AlarmBehavior RTN bits persist across polls until acked."""

    def test_rtn_persists_across_polls_without_ack(self) -> None:
        """RTN bit stays set across multiple poll cycles with no ack."""
        b = AlarmBehavior()
        b.calculate_rtn_bitmask(0b0001)  # poll 1: bit 0 active
        rtn_poll2 = b.calculate_rtn_bitmask(0b0000)  # poll 2: cleared → RTN
        rtn_poll3 = b.calculate_rtn_bitmask(0b0000)  # poll 3: still cleared
        assert rtn_poll2 & 0b0001, "RTN should be set after clear"
        assert rtn_poll3 & 0b0001, "RTN should persist without ack"

    def test_ack_clears_only_named_bits(self) -> None:
        """Acking bit 1 leaves bits 0 and 2 untouched in RTN."""
        b = AlarmBehavior()
        b.calculate_rtn_bitmask(0b111)
        b.calculate_rtn_bitmask(0b000)  # all three clear → RTN = 0b111
        b.acknowledge(0b010)  # ack bit 1 only
        rtn = b.calculate_rtn_bitmask(0b000)
        assert not (rtn & 0b010), "Acked bit 1 should be gone"
        assert rtn & 0b001, "Bit 0 RTN should remain"
        assert rtn & 0b100, "Bit 2 RTN should remain"

    def test_rtn_clears_when_alarm_reasserts(self) -> None:
        """AlarmBehavior clears RTN bit when the same alarm becomes active again."""
        b = AlarmBehavior()
        b.calculate_rtn_bitmask(0b01)  # active
        b.calculate_rtn_bitmask(0b00)  # cleared → RTN bit 0
        rtn = b.calculate_rtn_bitmask(0b01)  # re-asserted
        assert not (rtn & 0b01), "RTN should be gone once alarm re-fires"

    def test_reset_clears_all_state(self) -> None:
        b = AlarmBehavior()
        b.calculate_rtn_bitmask(0b11)
        b.calculate_rtn_bitmask(0b00)
        b.reset()
        rtn = b.calculate_rtn_bitmask(0b00)
        assert rtn == 0
