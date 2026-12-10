# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one way to change a device's commissioned state.

Before this, three paths changed it and no two agreed. The wizard wrote the
record twice per request and logged an audit row; bulk commissioning reached
past the service layer to the ORM and logged nothing, so a fleet
commissioning left no trace of who did it; the dev routes flipped the flag on
the record alone. None of them told the device, because until now the device
had no flag to tell.

Everything funnels here instead, so one reading of the code answers "what
happens when a device is commissioned?": the gateway record moves, the device
property is written as a persistent goal, and an audit row names the actor.
Adding a fourth caller adds no new behaviour to review.

The device event is *not* emitted here. ``set_device_properties`` writes through
``MeshServicePort``, whose write observers include ``DeviceEventLog``
(``core/devices/composition.py``), so the command is already recorded with the
source attribution passed below. Emitting one here would double-count it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.node_queries import get_config
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
from src.core.shared.clock import epoch

if TYPE_CHECKING:
    from src.core.devices.ports import AuditLogRepoPort, MeshServicePort, StorePort
    from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

# Audit actions. The wizard's own names for them, which log queries and the
# audit-logger routing match on.
_ACTION_COMMISSION = "commission_node"
_ACTION_DECOMMISSION = "decommission_node"


@dataclass(frozen=True)
class SetCommissionedResult:
    """What changed, and how far the device write got.

    ``device_write_status`` is ``set_device_properties``' verdict — ``"queued"``
    when the write was accepted, ``"failed"`` when it was refused. It is
    reported rather than raised on: the gateway record is the administrative
    truth (the flag is what gates auto-tracking), and the property is RW_NV so
    delivery retries until it converges. A device that is dark right now still
    ends up in service, and the caller can say "in service, still syncing"
    instead of pretending nothing happened or losing the operator's decision.
    """

    node_id: str
    commissioned: bool
    commissioned_at: float | None
    commissioned_by: str | None
    device_write_status: str
    device_write_failures: dict[str, list[str]]


def set_commissioned(
    store: StorePort,
    mesh_service: MeshServicePort,
    node_id: str,
    *,
    commissioned: bool,
    actor: str,
    source: tuple[SourceKind, SourceSubsystem],
    audit_log: AuditLogRepoPort | None = None,
    request_id: str | None = None,
    reason: str | None = None,
    extra_details: dict[str, Any] | None = None,
) -> SetCommissionedResult:
    """Put a device into service, or take it out of it.

    Args:
        node_id: The device to change.
        commissioned: True to put in service, False to withdraw it.
        actor: Who is responsible. Stored on the record and on the audit row —
            this is the answer to "who commissioned this?", so callers pass a
            real identity rather than a placeholder wherever they have one.
        source: Typed attribution for the device write, e.g.
            ``(SourceKind.OPERATOR, SourceSubsystem.COMMISSIONING_WIZARD)``.
        audit_log: Audit sink. Optional only because some callers (dev/test
            routes) legitimately have none; every operator-facing path passes
            one.
        reason: Free text stored on the audit row. Worth passing when the
            device is leaving service, where "why" is the interesting part.
        extra_details: Merged into the audit row's details. Lets a caller with
            richer context — the wizard's calibration readings, say — put it on
            the same row instead of writing a second one.

    Raises:
        NodeNotFoundError: No such device.

    Withdrawing service is deliberately non-destructive: the name,
    calibration, NV goals and history all stay. What clears is the stamp — a
    ``commissioned_at`` left behind on a withdrawn device would make it look
    live to every date-filtered query.
    """
    config = get_config(store, node_id)
    if config is None:
        raise NodeNotFoundError(node_id)

    # Device first: a refusal that raises (a detached device is a hard stop)
    # must not leave the record claiming a state nobody asked for.
    device_write = set_device_properties(
        store,
        mesh_service,
        node_id,
        {COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: commissioned}},
        source=source,
        source_actor=actor,
        request_id=request_id,
    )

    # Re-read: the device write above merges the property into the config's
    # nv_config and puts it. Building the record update from the snapshot taken
    # before that call would write the pre-merge config back over it, dropping
    # the queued goal — so an offline device would be marked commissioned in
    # the record with nothing left to replay when it rejoins.
    config = get_config(store, node_id)
    if config is None:
        raise NodeNotFoundError(node_id)

    stamped_at = epoch() if commissioned else None
    stamped_by = actor if commissioned else None
    store.put(
        NodeConfig,
        node_id,
        replace(
            config,
            commissioned_at=stamped_at,
            commissioned_by=stamped_by,
        ),
        source="set_commissioned",
    )

    if audit_log is not None:
        details: dict[str, Any] = {
            "commissioned": commissioned,
            "device_write_status": device_write.status,
        }
        if reason:
            details["reason"] = reason
        if extra_details:
            details.update(extra_details)
        audit_log.write(
            action=_ACTION_COMMISSION if commissioned else _ACTION_DECOMMISSION,
            target=node_id,
            user=actor,
            details=details,
        )

    return SetCommissionedResult(
        node_id=node_id,
        commissioned=commissioned,
        commissioned_at=stamped_at,
        commissioned_by=stamped_by,
        device_write_status=device_write.status,
        device_write_failures=dict(device_write.failed_properties or {}),
    )
