# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Nodes feature FastAPI dependencies."""

from typing import TYPE_CHECKING

from fastapi import Request

from src.core.devices.use_cases.node_service import NodeService

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from src.core.devices.ports import AuditLogRepoPort


def get_audit_log_repo(request: Request) -> "AuditLogRepoPort":
    """Factory for the audit log repository.

    Exposed on its own because not every audited operation belongs to
    ``NodeService``: use cases such as ``set_commissioned`` take the sink
    directly, so a route that calls one needs the repository without dragging
    in a service it does not otherwise use.
    """
    return request.app.state.audit_log_repo


def get_node_service(request: Request) -> NodeService:
    """Factory for NodeService dependency.

    Resolves the in-memory Store and the audit log + calibration repositories
    from app.state. The service writes
    NodeConfig fields exclusively through the Store and routes audit and
    calibration writes through dedicated repositories.

    Args:
        request: FastAPI request for accessing app.state.

    Returns:
        NodeService instance.
    """
    state = request.app.state
    return NodeService(
        store=state.store,
        audit_log_repo=state.audit_log_repo,
        calibration_repo=state.calibration_repo,
        mesh_service=state.mesh_service,
    )


def get_device_removed_hooks(request: Request) -> "tuple[Callable[[str, str], None], ...]":
    """What the packs forget when a device is deleted, each called with its node id and MAC.

    The lifespan gathers them from every pack's ``on_device_removed``. An app
    that never ran a lifespan has none, and its delete routes remove only what
    the core holds.
    """
    return getattr(request.app.state, "device_removed_hooks", ())


def get_device_commissioned_hooks(request: Request) -> "tuple[Callable[[str, datetime], None], ...]":
    """What the packs start when a device finishes commissioning, each called with its node id and the time.

    The lifespan gathers them from every pack's ``on_device_commissioned``. An
    app that never ran a lifespan has none.
    """
    return getattr(request.app.state, "device_commissioned_hooks", ())
