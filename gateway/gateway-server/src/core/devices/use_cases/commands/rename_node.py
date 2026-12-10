# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Rename a node."""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING

from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.exceptions.node_already_exists import NodeAlreadyExistsError
from src.core.devices.node_queries import get_config
from src.core.devices.use_cases.commands.update_metadata import update_name

if TYPE_CHECKING:
    from src.core.devices.ports import AuditLogRepoPort
    from src.core.devices.ports import StorePort as Store
    from src.core.devices.schemas.responses import NodeRenameResponse
    from src.core.devices.use_cases.node_service import NodeService

log = logging.getLogger(__name__)


def rename_node_command(
    node_id: str,
    name: str,
    node_service: NodeService,
    store: Store,
    *,
    actor: str = "unknown",
    auth_source: str = "unknown",
    audit_log: AuditLogRepoPort | None = None,
) -> NodeRenameResponse:
    """Validate and apply a node rename.

    A rename that changes the name writes one ``rename_node`` audit row
    naming who did it and through which sign-in, so a name an agent chose can
    be told apart from one a person typed.

    Returns NodeRenameResponse (with unchanged message if name matches current).
    Raises NodeNotFoundError (404) or NodeAlreadyExistsError (409).
    """
    from src.core.devices.schemas.responses import NodeRenameResponse

    config = get_config(store, node_id)
    if not config:
        raise NodeNotFoundError(node_id)

    old_name = config.name or node_id

    if name == old_name:
        return NodeRenameResponse(
            status="success",
            node_id=node_id,
            old_name=old_name,
            new_name=name,
            message="Name unchanged",
        )

    if node_service.check_duplicate_name(name, exclude_node_id=node_id):
        raise NodeAlreadyExistsError(name)

    update_name(store, node_id, name)

    with contextlib.suppress(NodeNotFoundError):
        node_service.update_node_name(node_id, name, updated_by="web_interface")

    log.info("Renamed node %s: '%s' → '%s'", node_id, old_name, name)
    if audit_log is not None:
        audit_log.write(
            action="rename_node",
            target=node_id,
            user=actor,
            details={"old_name": old_name, "new_name": name, "auth_source": auth_source},
        )
    return NodeRenameResponse(
        status="success",
        node_id=node_id,
        old_name=old_name,
        new_name=name,
        message=f"Node renamed to '{name}'",
    )
