# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Whether a node is still being set up, for the status rule's Setup rung.

A product whose packs turn on the setup status option (``SETUP_STATUS_RUNG`` in
``PackRegistration.status_options``) reads a node as ``pending`` while its
commissioning checklist is incomplete. "Incomplete" is the checklist's own
``complete`` flag, from the same ``get_node_checklist`` the checklist route
serves, so the status and the checklist cannot disagree about what is left.

The answer is a function of the node id, built once at startup and handed
to every place that derives a status for a route the console reads: the device
summaries behind the node list, the node detail and the device view
models. A product without the option gets no function at all, and each of those
places then derives exactly the status it derived before the option existed.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from src.core.commissioning.use_cases.queries.get_node_checklist import get_node_checklist
from src.core.devices.node_queries import get_detached_sync_records
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.devices.use_cases.queries.get_advanced_schema import get_advanced_schema, learned_set_views

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.devices.node_domain import NodeRegistry
    from src.core.devices.ports import StorePort
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

__all__ = [
    "SETUP_STATUS_RUNG",
    "SetupIncompleteFn",
    "make_setup_incomplete_fn",
    "setup_incomplete_for",
    "setup_status_enabled",
]

#: The status option that adds the Setup rung (``PackRegistration.status_options``).
SETUP_STATUS_RUNG = "setup_status_rung"

#: ``(node_id) -> True`` while that node's checklist is incomplete.
SetupIncompleteFn = Callable[[str], bool]


def setup_status_enabled(packs: Iterable[Any]) -> bool:
    """Whether any composed pack turns the Setup rung on."""
    return any(SETUP_STATUS_RUNG in getattr(pack, "status_options", ()) for pack in packs)


def make_setup_incomplete_fn(
    *,
    store: StorePort,
    node_registry: NodeRegistry | None,
    commands_manager: CommandsManager | None,
    learned_service_of: Callable[[], Any],
) -> Callable[[str], bool]:
    """The question the status rule asks, answered from the node's checklist.

    ``learned_service_of`` returns the learned-schema service when it is asked,
    not when this is built: the service starts after the read models that call
    this, and a node running an uploaded application takes its ``commission``
    settings from it. A node the store does not know is not being set up.
    """

    def setup_incomplete(node_id: str) -> bool:
        resolved = resolve_device(node_id, store, node_registry=node_registry, commands_manager=commands_manager)
        if resolved is None:
            return False
        learned = learned_set_views(learned_service_of(), resolved)
        schema = get_advanced_schema(resolved, node_id, learned)
        return not get_node_checklist(resolved, schema, get_detached_sync_records(store, node_id)).complete

    return setup_incomplete


def setup_incomplete_for(
    packs: Iterable[Any],
    *,
    store: StorePort,
    node_registry: NodeRegistry | None,
    commands_manager: CommandsManager | None,
    learned_service_of: Callable[[], Any],
) -> SetupIncompleteFn | None:
    """The setup question for a product whose packs turn the option on, else None."""
    if not setup_status_enabled(packs):
        return None
    return make_setup_incomplete_fn(
        store=store,
        node_registry=node_registry,
        commands_manager=commands_manager,
        learned_service_of=learned_service_of,
    )
