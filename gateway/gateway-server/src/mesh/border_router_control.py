# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Border-router control: the network-refresh commands a stack may offer.

``BorderRouterControlClient`` names wsbrd's two verbs (the PAN-version and RPL
DODAG-version bumps); an adapter whose stack has them returns one as its
``network_refresh``. The D-Bus implementation is wsbrd's own
(``border_router.wsbrd_dbus``); the in-memory one here counts the requests.

These are *commands*, so failures are surfaced to the caller as a status dict
rather than swallowed.
"""

from abc import ABC, abstractmethod
from typing import Any


class BorderRouterControlClient(ABC):
    """Abstract base class for wsbrd border-router control commands."""

    @abstractmethod
    async def increment_pan_version(self) -> dict[str, Any]:
        """Force a Wi-SUN PAN Version increment.

        Returns:
            Status dict: ``{"status": "success"|"failed", "message": str}``.
        """

    @abstractmethod
    async def increment_rpl_dodag_version(self) -> dict[str, Any]:
        """Force an RPL DODAG version increment (global routing-tree repair).

        Returns:
            Status dict: ``{"status": "success"|"failed", "message": str}``.
        """

    @abstractmethod
    async def close(self) -> None:
        """Release resources."""


class MockBorderRouterControlClient(BorderRouterControlClient):
    """In-memory control client for development/testing.

    Records each invocation and reports success without touching D-Bus.
    """

    def __init__(self) -> None:
        self.pan_version_increments = 0
        self.rpl_dodag_version_increments = 0

    async def increment_pan_version(self) -> dict[str, Any]:
        """Record a PAN version increment request."""
        self.pan_version_increments += 1
        return {"status": "success", "message": "PAN version increment requested (mock)"}

    async def increment_rpl_dodag_version(self) -> dict[str, Any]:
        """Record an RPL DODAG version increment request."""
        self.rpl_dodag_version_increments += 1
        return {"status": "success", "message": "RPL DODAG version increment requested (mock)"}

    async def close(self) -> None:
        """No-op for mock client."""
