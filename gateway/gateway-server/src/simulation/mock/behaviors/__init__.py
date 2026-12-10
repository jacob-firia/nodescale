# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Behavior modules for mock nodes.

The framework's behaviours. A pack adds its own node behaviours beside its
node types.
"""

from src.simulation.mock.behaviors.alarm import AlarmBehavior

__all__ = [
    "AlarmBehavior",
]
