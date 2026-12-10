# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency factories for system feature."""

from __future__ import annotations

from fastapi import Request  # noqa: TC002

from src.api.dependencies._resolver import _resolve_from_state
from src.infrastructure.providers.system import (
    HostNetworkClient,
    HostTimeClient,
    RegistryClient,
)


def get_registry_client(request: Request) -> RegistryClient:
    """Get the RegistryClient singleton from app state.

    Raises:
        ApiError(503): if the registry client is not initialized.
    """
    return _resolve_from_state(request, "registry_client", RegistryClient)


async def get_host_network_client(request: Request) -> HostNetworkClient:
    """Get the HostNetworkClient singleton from app state.

    Raises:
        ApiError(503): if the host network client is not initialized.
    """
    return _resolve_from_state(request, "host_network_client", HostNetworkClient)


async def get_host_time_client(request: Request) -> HostTimeClient:
    """Get the HostTimeClient singleton from app state.

    Singleton so the D-Bus connection is established once rather than per request.

    Raises:
        ApiError(503): if the host time client is not initialized.
    """
    return _resolve_from_state(request, "host_time_client", HostTimeClient)
