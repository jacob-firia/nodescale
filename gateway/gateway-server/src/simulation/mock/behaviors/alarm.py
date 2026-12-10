# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Alarm behavior module for hysteresis and RTN evaluation."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AlarmBehavior:
    """Alarm evaluation behavior with hysteresis support.

    Provides alarm state machine logic for mock nodes.
    """

    # Alarm state tracking per alarm_id
    alarm_states: dict[int, bool] = field(default_factory=dict)
    previous_active_bitmask: int = 0
    alarms_rtn_persistent: int = 0

    def evaluate_threshold(
        self,
        value: float,
        alarm_id: int,
        threshold_trip: float,
        threshold_rtn: float,
    ) -> bool:
        """Evaluate threshold with hysteresis.

        Args:
            value: Current measurement value
            alarm_id: Alarm identifier
            threshold_trip: Value to trip alarm
            threshold_rtn: Value to return to normal

        Returns:
            True if alarm is tripped
        """
        is_tripped = self.alarm_states.get(alarm_id, False)

        if is_tripped:
            # Already tripped - check for return
            if value < threshold_rtn:
                is_tripped = False
        else:
            # Not tripped - check for trip
            if value > threshold_trip:
                is_tripped = True

        self.alarm_states[alarm_id] = is_tripped
        return is_tripped

    def calculate_rtn_bitmask(self, current_active_bitmask: int) -> int:
        """Calculate RTN bitmask with persistence.

        RTN bits are set when alarms clear and persist until acknowledged.

        Args:
            current_active_bitmask: Current active alarm bitmask

        Returns:
            Updated RTN bitmask
        """
        # Find newly cleared alarms
        newly_cleared = self.previous_active_bitmask & ~current_active_bitmask

        # Add newly cleared to persistent RTN
        self.alarms_rtn_persistent |= newly_cleared

        # Remove any that are now active again
        self.alarms_rtn_persistent &= ~current_active_bitmask

        # Update tracking
        self.previous_active_bitmask = current_active_bitmask

        return self.alarms_rtn_persistent

    def acknowledge(self, ack_mask: int) -> None:
        """Acknowledge alarms, clearing RTN bits.

        Args:
            ack_mask: Bitmask of alarms to acknowledge
        """
        self.alarms_rtn_persistent &= ~ack_mask

    def reset(self) -> None:
        """Reset all alarm state."""
        self.alarm_states.clear()
        self.previous_active_bitmask = 0
        self.alarms_rtn_persistent = 0
