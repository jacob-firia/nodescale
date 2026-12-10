# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Time jump detection for mesh network time synchronization.

Detects when the system wall clock (time.time()) jumps unexpectedly due to:
- NTP corrections (step adjustments vs slew)
- System suspend/resume
- Manual time changes

Uses monotonic time as a stable reference to detect wall clock drift.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Optional

log = logging.getLogger(__name__)

# Default threshold: 100ms jump triggers a warning
DEFAULT_TIME_JUMP_THRESHOLD_MS = 100


@dataclass
class TimeJumpEvent:
    """Represents a detected time jump event."""

    wall_time_before: float  # time.time() at previous check
    wall_time_after: float  # time.time() at current check
    monotonic_elapsed_ms: float  # Actual elapsed time per monotonic clock
    wall_elapsed_ms: float  # Elapsed time per wall clock
    jump_ms: float  # Difference (wall - monotonic), positive = forward jump
    timestamp_ms: int  # Current timestamp in ms (what would be broadcast)


class TimeJumpDetector:
    """Detects jumps in wall clock time using monotonic time as reference.

    The wall clock (time.time()) can be adjusted by NTP, causing sudden jumps.
    The monotonic clock (time.monotonic()) always moves forward at a steady rate.

    By comparing the elapsed time on both clocks between calls, we can detect
    when the wall clock has jumped forward or backward unexpectedly.

    Usage:
        detector = TimeJumpDetector(threshold_ms=100)

        # In your periodic loop:
        timestamp_ms, jump_event = detector.get_timestamp_with_check()
        if jump_event:
            log.warning(f"Time jumped by {jump_event.jump_ms:.1f}ms")

        # Use timestamp_ms for your broadcast
    """

    def __init__(self, threshold_ms: float = DEFAULT_TIME_JUMP_THRESHOLD_MS):
        """Initialize the time jump detector.

        Args:
            threshold_ms: Minimum jump size (in milliseconds) to report.
                          Jumps smaller than this are ignored as normal drift.
        """
        self.threshold_ms = threshold_ms

        # Initialize reference points
        self._last_wall_time: Optional[float] = None
        self._last_monotonic: Optional[float] = None

        # Statistics
        self.jump_count = 0
        self.total_jump_ms = 0.0
        self.max_jump_ms = 0.0

    def get_timestamp_with_check(self) -> tuple[int, Optional[TimeJumpEvent]]:
        """Get current timestamp in ms and check for time jumps.

        Returns:
            Tuple of (timestamp_ms, jump_event).
            - timestamp_ms: Current epoch time in milliseconds (for broadcast)
            - jump_event: TimeJumpEvent if a jump was detected, None otherwise
        """
        now_wall = time.time()
        now_mono = time.monotonic()
        timestamp_ms = int(1000 * now_wall)

        jump_event = None

        if self._last_wall_time is not None and self._last_monotonic is not None:
            # Calculate elapsed time on both clocks
            wall_elapsed_ms = (now_wall - self._last_wall_time) * 1000
            mono_elapsed_ms = (now_mono - self._last_monotonic) * 1000

            # The difference is how much wall clock jumped relative to reality
            jump_ms = wall_elapsed_ms - mono_elapsed_ms

            if abs(jump_ms) >= self.threshold_ms:
                jump_event = TimeJumpEvent(
                    wall_time_before=self._last_wall_time,
                    wall_time_after=now_wall,
                    monotonic_elapsed_ms=mono_elapsed_ms,
                    wall_elapsed_ms=wall_elapsed_ms,
                    jump_ms=jump_ms,
                    timestamp_ms=timestamp_ms,
                )

                # Update statistics
                self.jump_count += 1
                self.total_jump_ms += abs(jump_ms)
                self.max_jump_ms = max(self.max_jump_ms, abs(jump_ms))

        # Update reference points for next call
        self._last_wall_time = now_wall
        self._last_monotonic = now_mono

        return timestamp_ms, jump_event

    def get_stats(self) -> dict[str, Any]:
        """Get accumulated jump statistics.

        Returns:
            Dictionary with jump_count, total_jump_ms, max_jump_ms, avg_jump_ms
        """
        return {
            "jump_count": self.jump_count,
            "total_jump_ms": self.total_jump_ms,
            "max_jump_ms": self.max_jump_ms,
            "avg_jump_ms": (self.total_jump_ms / self.jump_count if self.jump_count > 0 else 0.0),
        }

    def reset_stats(self) -> None:
        """Reset jump statistics (but keep reference points)."""
        self.jump_count = 0
        self.total_jump_ms = 0.0
        self.max_jump_ms = 0.0
