# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0
"""Node and device identity types.

NewType IDs with validated factory functions, ensuring empty or whitespace-only
values are rejected at construction time.
"""

from __future__ import annotations

from typing import NewType

NodeId = NewType("NodeId", str)
DeviceId = NewType("DeviceId", str)


def make_node_id(value: str) -> NodeId:
    """Create a NodeId, rejecting empty or whitespace-only values.

    Args:
        value: Raw string identifier.

    Returns:
        Typed NodeId.

    Raises:
        ValueError: If value is empty or whitespace-only.
    """
    if not value or not value.strip():
        raise ValueError("NodeId cannot be empty")
    return NodeId(value)


def make_device_id(value: str) -> DeviceId:
    """Create a DeviceId, rejecting empty or whitespace-only values.

    Args:
        value: Raw string identifier (typically a MAC address).

    Returns:
        Typed DeviceId.

    Raises:
        ValueError: If value is empty or whitespace-only.
    """
    if not value or not value.strip():
        raise ValueError("DeviceId cannot be empty")
    return DeviceId(value)
