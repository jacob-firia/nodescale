# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Compose the gateway context every view-model build reads.

The core fills each device's context with what it owns, when the device was
last heard and the sync state of the properties written to it, and asks the
product for the rest through one pack's ``PackServices.view_context``. Two
packs giving one would leave the context to whichever came last, and the other
pack's view models would read fields it never set, so startup stops and names
both.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.composition.errors import PackConflictError
from src.core.devices.use_cases.services.gateway_context_service import GatewayContextService

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.composition.contract import PackServices
    from src.core.devices.use_cases.services.gateway_context_service import ViewContextSource

__all__ = ["compose_gateway_context", "composed_view_context"]


def composed_view_context(built: Iterable[tuple[str, PackServices]]) -> ViewContextSource | None:
    """The one view context the packs give, or None when none gives one.

    ``built`` pairs each pack's id with what one of its lifespan builders
    returned. Raises ``PackConflictError`` when more than one pack gives one.
    """
    given = [(pack_id, served.view_context) for pack_id, served in built if served.view_context is not None]
    owners = list(dict.fromkeys(pack_id for pack_id, _ in given))
    if len(owners) > 1:
        raise PackConflictError([f"view_context is given by {' and '.join(owners)}; one pack at most may give it"])
    if len({id(source) for _, source in given}) > 1:
        raise PackConflictError([f"view_context is given more than once by {owners[0]}"])
    return given[0][1] if given else None


def compose_gateway_context(
    built: Iterable[tuple[str, PackServices]], commands_manager: Any | None = None
) -> GatewayContextService:
    """The context service over the packs' view context and the core's per-device fields."""
    return GatewayContextService(composed_view_context(built), commands_manager=commands_manager)
