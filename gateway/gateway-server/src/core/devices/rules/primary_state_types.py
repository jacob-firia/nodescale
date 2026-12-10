# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The tone vocabulary a device's primary state badge is drawn in.

``PrimaryStateTone`` is the semantic tone every view model's primary state
carries; the UI translates it to concrete colors via @iot/ui. A pack that
resolves a richer primary state for its own devices builds it on this tone.
"""

from __future__ import annotations

from enum import Enum


class PrimaryStateTone(str, Enum):
    """Semantic tone for the primary state badge.

    The UI translates these to concrete colors via @iot/ui.
    """

    SUCCESS = "success"  # Operating normally
    WARNING = "warning"  # Needs attention: a protective or operator override
    ERROR = "error"  # Faulted, offline or safety-interlocked
    NEUTRAL = "neutral"  # Disabled (administrative), unknown
    INFO = "info"  # Informational (reserved for future)
