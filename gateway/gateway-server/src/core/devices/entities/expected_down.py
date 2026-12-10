# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Expected-down state for a device.

Tracks gateway-initiated reboot/OTA windows so polling can be
suppressed during the period the firmware is structurally
unreachable (Wi-SUN rejoin in progress, CoAP socket unbound).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ExpectedDownCause = Literal["operator_reboot", "ota_install"]


@dataclass(frozen=True)
class ExpectedDownStatus:
    """Immutable snapshot of a device's expected-down state.

    The device aggregate replaces the entire object on transitions
    rather than mutating fields.

    Two-clock semantics: ``is_expired`` bounds the whole
    window (chip visibility, counts); ``is_suppressed`` bounds the poll
    skip, which starts only at ``skip_from_epoch`` so a node stays
    observable through a reboot countdown. ``skip_from_epoch`` defaults
    to ``0.0`` — a sentinel meaning "no delay":
    any unexpired window is suppressed immediately.
    Callers wanting delayed suppression pass an explicit future epoch.
    """

    deadline_epoch: float
    cause: ExpectedDownCause
    set_at_epoch: float
    skip_from_epoch: float = 0.0

    def is_expired(self, now_epoch: float) -> bool:
        """True when the deadline has already elapsed."""
        return now_epoch >= self.deadline_epoch

    def is_suppressed(self, now_epoch: float) -> bool:
        """True while polls should be skipped: skip_from <= now < deadline."""
        return self.skip_from_epoch <= now_epoch < self.deadline_epoch
