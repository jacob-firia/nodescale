# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Build node detail response from all data sources."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.devices.pack_records import PACK_STORE_RECORDS
from src.core.devices.rules.feature_set_fields import FEATURE_SET_FIELDS, DetailContext
from src.core.devices.use_cases.queries.build_node_detail import build_node_detail

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.core.devices.records import NodeConfig
    from src.core.devices.schemas.device_note_schemas import DeviceNote
    from src.core.devices.schemas.node import NodeDetail


def get_node_detail(
    config: NodeConfig,
    node: Any,
    alarm_registry: Any,
    db: Session,
    position_nv: dict[str, dict[str, Any]] | None = None,
    notes: list[DeviceNote] | None = None,
    commissioned: bool | None = None,
    *,
    setup_incomplete: bool = False,
    store: Any = None,
) -> NodeDetail:
    """Gather all sources and build a NodeDetail response.

    Args:
        config: Node configuration record (from Store).
        node: NodeDomain object (may be None if offline).
        alarm_registry: AlarmRegistry keyed by node_id.
        db: The request's database session, for the tables a pack's detail
            fields read.
        position_nv: Where the operator put this device, from
            ``node_queries.get_position_nv_view`` -- the operator's
            placement, not the device's GPS reading.
        notes: Operator notes for this node, newest first.
        commissioned: The device's reported ``node.commissioned``, from
            ``node_queries.get_commissioned``.
        setup_incomplete: The node's commissioning checklist is incomplete, for
            a product that turns on the setup status option.
        store: The Store, for the fields the packs' records kept beside the
            node fill (``PackStoreRecord.detail_fields``); None fills none.

    Returns:
        NodeDetail populated from all data sources.
    """
    node_id = config.node_id
    alarm_manager = alarm_registry.get(node_id)
    alarm_counts_dict = alarm_registry.get_alarm_counts(node_id)
    feature_sets = node.get_all_feature_data() if node else {}
    extra_fields = PACK_STORE_RECORDS.detail_fields(store, node_id) if store is not None else {}
    extra_fields |= FEATURE_SET_FIELDS.detail(
        node, feature_sets, DetailContext(node_id=node_id, alarm_manager=alarm_manager, session=db)
    )
    return build_node_detail(
        config=config,
        node=node,
        alarm_manager=alarm_manager,
        alarm_counts_dict=alarm_counts_dict,
        extra_fields=extra_fields,
        position_nv=position_nv,
        notes=notes,
        commissioned=commissioned,
        setup_incomplete=setup_incomplete,
    )
