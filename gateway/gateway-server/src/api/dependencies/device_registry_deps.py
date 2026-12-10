# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Dependency factories for device aggregate registries."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state

if TYPE_CHECKING:
    from src.core.devices.aggregate.device_aggregate import DeviceRegistry
    from src.core.devices.device_domain import NodeIndex
    from src.core.devices.node_domain import NodeRegistry


async def get_device_registry(request: Request) -> DeviceRegistry:
    """Get DeviceRegistry singleton from app.state."""
    from src.core.devices.aggregate.device_aggregate import DeviceRegistry

    return _resolve_from_state(request, "device_registry", DeviceRegistry)


async def get_node_registry(request: Request) -> NodeRegistry:
    """Get NodeRegistry singleton from app.state."""
    from src.core.devices.node_domain import NodeRegistry

    return _resolve_from_state(request, "node_registry", NodeRegistry)


def get_node_index(request: Request) -> NodeIndex:
    """Get NodeIndex singleton from app.state."""
    from src.core.devices.device_domain import NodeIndex

    return _resolve_from_state(request, "node_index", NodeIndex)
