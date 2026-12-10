# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's commissioning checklist: what must still be set before it is in service.

The console's settings box, a site's own dashboard and an agent all ask the same
question of a newly discovered node, so the gateway answers it once here, and
each reads the answer instead of deciding for itself.

The list holds:

- the node's name, done once it is no longer the one discovery gave it
  (``N-<n>``, or its id);
- each setting the node's spec marks ``commission: true`` (compiled or learned
  set alike, from the node's schema), done once a write of it has synced on the
  node. A value the node only reported itself (its default, or one the gateway
  captured from it at boot) does not count: someone has to choose it. A
  detached node keeps the settings it synced: detaching clears its live sync
  records but not the stored ones, which the list reads for any setting no
  one has written since;
- for a node whose kind has a service state (``DeviceKind.in_service_toggle``),
  last, whether the gateway's record has put it in service. So ``complete``
  means "in service" for every kind, and the console, dashboards and agents all
  read it here instead of deciding it themselves. The item names the
  service-state property, so a client can leave it out of the settings it
  edits: only the audited route writes it. It carries the
  ``put-in-service`` action, telling an agent it may do this itself, only when
  the kind declares its service state moves no hardware.

Location is not on the list.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal, Protocol

from src.core.commissioning.use_cases.schemas.commissioning_schemas import ChecklistItem, NodeChecklistResponse
from src.core.devices.constants.commissioned_property import COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY
from src.core.devices.rules.device_classification import agent_may_put_in_service, takes_service_state
from src.core.devices.rules.geo import DEFAULT_NAME_PATTERN
from src.core.devices.use_cases.commands.commands_domain import SyncStatus

if TYPE_CHECKING:
    from src.core.devices.records import PropertySyncEntry, PropertySyncSnapshot
    from src.core.devices.schemas.advanced_schemas import AdvancedSchemaResponse

__all__ = ["get_node_checklist", "is_discovery_name", "setting_state", "stored_setting_state"]


class ResolvedNode(Protocol):
    """What the checklist reads of a resolved device (``ResolvedDevice`` has it)."""

    @property
    def node_id(self) -> str: ...
    @property
    def device_id(self) -> str: ...
    @property
    def name(self) -> str: ...
    @property
    def sync_states(self) -> dict[str, dict[str, Any]]: ...
    @property
    def device_type(self) -> str | None: ...
    @property
    def commissioned_at(self) -> float | None: ...


def is_discovery_name(name: str | None, *ids: str | None) -> bool:
    """Whether ``name`` is still one the node was given rather than one a person chose."""
    return not name or not name.strip() or DEFAULT_NAME_PATTERN.match(name) is not None or name in ids


def setting_state(sync_state: Any) -> Literal["missing", "pending", "done"]:
    """A commission setting's state from its sync record (``None`` when nobody has written it)."""
    if sync_state is None or getattr(sync_state, "auto_captured", False):
        return "missing"
    return "done" if sync_state.sync_status is SyncStatus.SYNCED else "pending"


def stored_setting_state(entry: PropertySyncEntry | None) -> Literal["missing", "pending", "done"]:
    """A commission setting's state from its stored sync record, as ``setting_state`` reads a live one."""
    if entry is None or not entry.has_desired() or entry.auto_captured:
        return "missing"
    return "done" if entry.sync_status == SyncStatus.SYNCED.value else "pending"


def _state(
    resolved: ResolvedNode, stored: PropertySyncSnapshot | None, set_name: str, prop: str
) -> Literal["missing", "pending", "done"]:
    """A setting's state: from its live record, or, while the node is detached, from its stored one.

    A live record an operator wrote while the node was detached is newer than
    the stored one and wins, as it does when the node is attached again.
    """
    live = resolved.sync_states.get(set_name, {}).get(prop)
    if stored is None or (live is not None and not getattr(live, "auto_captured", False)):
        return setting_state(live)
    return stored_setting_state(stored.get(set_name, prop))


def get_node_checklist(
    resolved: ResolvedNode, schema: AdvancedSchemaResponse, stored: PropertySyncSnapshot | None = None
) -> NodeChecklistResponse:
    """The checklist of the node ``resolved``, whose schema (with its learned sets) is ``schema``.

    ``stored`` is the node's stored sync records while it is detached
    (``get_detached_sync_records``), None while it is attached.
    """
    named = not is_discovery_name(resolved.name, resolved.node_id, resolved.device_id)
    items = [ChecklistItem(kind="name", label="Name", state="done" if named else "missing")]
    for set_name, feature_set in schema.feature_sets.items():
        for prop in feature_set.properties:
            if prop.hints is None or not prop.hints.commission:
                continue
            items.append(
                ChecklistItem(
                    kind="setting",
                    label=prop.hints.label or prop.name,
                    state=_state(resolved, stored, set_name, prop.name),
                    feature_set=set_name,
                    property_name=prop.name,
                )
            )
    if takes_service_state(resolved.device_type):
        items.append(
            ChecklistItem(
                kind="in_service",
                label="In service",
                state="done" if resolved.commissioned_at is not None else "missing",
                feature_set=COMMISSIONED_FEATURE_SET,
                property_name=COMMISSIONED_PROPERTY,
                action="put-in-service" if agent_may_put_in_service(resolved.device_type) else None,
            )
        )
    return NodeChecklistResponse(
        node_id=resolved.node_id,
        complete=all(item.state == "done" for item in items),
        items=items,
    )
