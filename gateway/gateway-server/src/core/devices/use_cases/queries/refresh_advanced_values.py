# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Refresh advanced property values by polling the device then reading the twin."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.devices.exceptions import MeshCommandTimeoutError, NodeNotFoundError
from src.core.devices.features.advanced.exceptions.advanced_exceptions import (
    UnknownFeatureSetError,
    UnknownPropertyError,
)
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.mesh import FEATURES

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.schemas.advanced_schemas import AdvancedValuesResponse
    from src.mesh.service import MeshService


def validate_read_targets(targets: Mapping[str, list[str]] | None) -> dict[str, list[str]] | None:
    """Check every target names a real property; return them, or None for "everything".

    Unknown names are refused here rather than skipped downstream: the on-demand
    queue drops what it does not recognise with a log line, and a caller that
    mistyped ``curGX`` would otherwise get a 200 whose ``curGx`` is as old as
    the twin — under a "refreshed" banner.
    """
    if targets is None:
        return None
    # Names first, emptiness second: ``{"typo": []}`` is a mistake to refuse,
    # not a request for everything.
    for feature_set, props in targets.items():
        fs_def = FEATURES.get(feature_set)
        if fs_def is None:
            raise UnknownFeatureSetError(feature_set)
        for prop_name in props:
            if fs_def.get_prop_by_name(prop_name) is None:
                raise UnknownPropertyError(prop_name, feature_set)
    cleaned = {fs: list(props) for fs, props in targets.items() if props}
    return cleaned or None


async def refresh_advanced_values(
    node_id: str,
    device_id: str,
    mesh_service: MeshService,
    store: Any,
    node_registry: Any,
    commands_manager: Any,
    build_values_response: Any,
    *,
    targets: Mapping[str, list[str]] | None = None,
) -> AdvancedValuesResponse:
    """Poll the device immediately and return refreshed advanced property values.

    Args:
        node_id: Node identifier.
        device_id: Hardware device ID (MAC-derived) for CoAP polling.
        mesh_service: Mesh transport for triggering the poll.
        store: In-memory store for resolving device state.
        node_registry: Node registry for the resolver.
        commands_manager: Commands manager for the resolver.
        build_values_response: Callable to build the response from a ResolvedDevice.
        targets: ``{feature_set: [property, ...]}`` to read now. None or empty
            reads every property (``fget``); otherwise a plain ``get`` carries
            exactly these, fresh, and the rest of the response is the twin.

    Returns:
        AdvancedValuesResponse with refreshed property values.

    Raises:
        UnknownFeatureSetError, UnknownPropertyError: a target does not exist.
        MeshCommandTimeoutError: 504 if the device did not answer the poll.
        NodeNotFoundError: 404 if node not found after poll.
    """
    wanted = validate_read_targets(targets)
    # The poll's return value is the whole point of the route: on a timeout the
    # twin still holds whatever it last heard, so discarding the bool and
    # reading it anyway would return stale values under a "refreshed" banner —
    # precisely the wrong answer for an operator checking whether a write
    # landed. A 504 says "the device did not answer", which is the truth.
    if wanted is None:
        answered = await mesh_service.poll_node_and_wait(device_id, full_get=True)
        verb = "fget"
    else:
        answered = await mesh_service.poll_node_and_wait(device_id, targets=wanted)
        verb = "get"
    if not answered:
        raise MeshCommandTimeoutError(verb)
    resolved = resolve_device(node_id, store, node_registry=node_registry, commands_manager=commands_manager)
    if not resolved:
        raise NodeNotFoundError(node_id)
    return build_values_response(resolved)  # type: ignore[no-any-return]
