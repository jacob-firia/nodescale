# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Wi-SUN network settings FastAPI dependencies.

Its own module rather than part of gateway_deps, so a router can import it
without gateway_deps' chain into the RCP and persistence adapters.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request  # noqa: TC002 -- FastAPI resolves it at runtime

from src.api.dependencies._resolver import _resolve_from_state
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate

if TYPE_CHECKING:
    from collections.abc import Callable


async def get_wisun_network_sources(request: Request) -> Any:
    """Get the Wi-SUN card's fact sources (``WisunNetworkSources``) from app.state.

    Raises:
        ApiError: If they are not initialized.
    """
    return _resolve_from_state(request, "wisun_network_sources", object)


def get_wsbrd_fake_radio(request: Request) -> Any:
    """Get the mock-mode stand-in for wsbrd (``FakeWsbrdRadio``) from app.state.

    Present only when dev endpoints are enabled, which is also the only time
    the route that uses it is mounted.

    Raises:
        ApiError: If it is not initialized.
    """
    return _resolve_from_state(request, "wsbrd_fake_radio", object)


def get_wsbrd_gate(request: Request) -> WsbrdGate:
    """Get the one gate every operation on wsbrd takes (``WsbrdGate``) from app.state.

    Raises:
        ApiError: If it is not initialized.
    """
    return _resolve_from_state(request, "wsbrd_gate", WsbrdGate)


async def get_wisun_operations(request: Request) -> Any:
    """Get the Wi-SUN card's size change, start and restart runner (``WisunOperations``) from app.state.

    Raises:
        ApiError: If it is not initialized.
    """
    return _resolve_from_state(request, "wisun_operations", object)


async def get_network_rename(request: Request) -> Any:
    """Get the Wi-SUN network rename (``NetworkRename``) from app.state.

    Raises:
        ApiError: If it is not initialized.
    """
    return _resolve_from_state(request, "network_rename", object)


def get_network_switch(request: Request) -> Any:
    """Get the switch of the mesh radio to a new network name (``NetworkSwitch``) from app.state.

    Raises:
        ApiError: If it is not initialized.
    """
    return _resolve_from_state(request, "network_switch", object)


def refuse_while_renaming(what: str) -> Callable[[Request], None]:
    """A dependency that refuses a route with 409 while a network rename is active.

    For the routes that start a job sending to many nodes (a firmware rollout,
    a multicast campaign). From the first new name sent until the switch or a
    cancel, nodes hold or are being sent a name the gateway does not use yet;
    a firmware update reboots them onto whichever they hold, and competes with
    the rename for the mesh.

    Args:
        what: The job, completing "so ... cannot start", e.g. "a firmware rollout".
    """

    def dependency(request: Request) -> None:
        rename = getattr(request.app.state, "network_rename", None)
        if rename is not None:
            rename.refuse_if_active(what)

    return dependency
