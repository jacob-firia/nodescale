# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Write-behind persistence layer for the Store.

Maps between frozen store records and SQLAlchemy ORM models.
- hydrate_store(): startup — loads DB rows into Store (one-time)
- make_flush_callback(): creates the callback for Store.set_persistence_callback()

The record types a pack keeps (``PackRegistration.store_records``) are read and
written by the pack's own ``load`` and ``save`` (``src.core.devices.pack_records``).

ORM models are NOT modified. This layer only reads/writes through them.
"""

from __future__ import annotations

import logging
from collections.abc import Callable  # noqa: TC003
from typing import TYPE_CHECKING, Any

from src.core.devices.pack_records import PACK_STORE_RECORDS
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from src.infrastructure.store.store import Store

log = logging.getLogger(__name__)


def hydrate_store(store: Store, db: Session) -> dict[str, int]:
    """Load persistent record types from DB into the Store.

    Called once at startup. After this, the DB is not read — the Store
    is the only read path.

    Returns:
        Dict of record type name -> count loaded, for logging.
    """
    from src.infrastructure.persistence.models.node_models import NodeModel

    counts: dict[str, int] = {}

    # ``store.hydrate`` rather than ``store.put`` throughout: the persistence
    # callback is already installed by this point, so a put here would flush
    # each record straight back to the row it was just read from.

    # Hydrate NodeConfig from NodeModel.  No device_type is computed
    # here — role classification stays in-memory (see
    # ``src/core/devices/rules/device_type_helpers.py``), because a stored role
    # is a derived value that goes stale when a device changes what it is.
    # ``feature_mask`` is different and is loaded: it is the firmware's own
    # declaration about itself, so boot-time seeding can rebuild roles from it
    # instead of leaving every device typeless until its first poll.
    wp_count = 0
    for row in db.query(NodeModel).all():
        config = NodeConfig(
            node_id=row.node_id,
            device_id=row.device_id,
            name=row.name or "",
            is_detached=bool(getattr(row, "is_detached", False)),
            commissioned_at=row.commissioned_at.timestamp() if row.commissioned_at else None,
            commissioned_by=row.commissioned_by,
            nv_config=row.nv_config or {},
            feature_mask=row.feature_mask,
        )
        store.hydrate(NodeConfig, row.node_id, config, source="hydration")
        wp_count += 1
    counts["NodeConfig"] = wp_count

    counts["PropertySyncSnapshot"] = _hydrate_property_sync(store, db)

    # The record types the packs keep, each read from its pack's own tables.
    for pack_record in PACK_STORE_RECORDS.all():
        if not store.is_registered(pack_record.record_type):
            continue
        loaded = 0
        for key, record in pack_record.load(db):
            store.hydrate(pack_record.record_type, key, record, source="hydration")
            loaded += 1
        counts[pack_record.record_type.__name__] = loaded

    log.info("Store hydrated from DB: %s", counts)
    return counts


def _hydrate_property_sync(store: Store, db: Session) -> int:
    """Rebuild one PropertySyncSnapshot per node from the property_sync rows.

    Returns the number of *nodes* loaded, not rows — the snapshot is the
    Store's unit, and reporting rows here would make the startup log look like
    a different order of magnitude than the other two types.
    """
    from src.infrastructure.persistence.models.property_sync_model import PropertySyncModel

    by_node: dict[str, dict[str, dict[str, PropertySyncEntry]]] = {}
    for row in db.query(PropertySyncModel).all():
        entry = PropertySyncEntry(
            desired=row.desired,
            reported=row.reported,
            sync_status=row.sync_status,
            undo_value=row.undo_value,
            queued_at=row.queued_at,
            source_kind=row.source_kind,
            source_subsystem=row.source_subsystem,
            auto_captured=bool(row.auto_captured),
        )
        by_node.setdefault(row.node_id, {}).setdefault(row.feature_set, {})[row.prop] = entry

    for node_id, entries in by_node.items():
        store.hydrate(
            PropertySyncSnapshot,
            node_id,
            PropertySyncSnapshot(node_id=node_id, entries=entries),
            source="hydration",
        )
    return len(by_node)


def make_flush_callback(db: Session) -> Callable[[type, str, Any], None]:
    """Create a persistence callback for Store.set_persistence_callback().

    The callback is invoked by Store.put() for persistent record types.
    It maps the frozen record back to the ORM model and commits.

    Args:
        db: Long-lived SQLAlchemy session (same one used throughout lifespan)

    Returns:
        Callback function with signature (record_type, key, record) -> None
    """

    def _flush(record_type: type, key: str, record: Any) -> None:
        try:
            if record_type is NodeConfig:
                _flush_node_config(db, key, record)
            elif record_type is PropertySyncSnapshot:
                _flush_property_sync(db, key, record)
            elif (pack_record := PACK_STORE_RECORDS.for_type(record_type)) is not None:
                pack_record.save(db, key, record)
            else:
                log.debug("No flush handler for persistent type %s", record_type.__name__)
        except Exception:
            log.exception("Failed to flush %s[%s] to DB — re-raising to caller", record_type.__name__, key)
            db.rollback()
            raise

    return _flush


def _flush_node_config(db: Session, key: str, record: NodeConfig | None) -> None:
    from datetime import UTC, datetime

    from src.infrastructure.persistence.models.node_models import NodeModel

    if record is None:
        # Delete
        db.query(NodeModel).filter_by(node_id=key).delete()
        db.commit()
        return

    row = db.query(NodeModel).filter_by(node_id=key).first()
    commissioned_dt = (
        datetime.fromtimestamp(record.commissioned_at, tz=UTC) if record.commissioned_at is not None else None
    )
    if row:
        # Update existing row
        row.name = record.name
        row.device_id = record.device_id
        row.is_detached = record.is_detached
        row.nv_config = record.nv_config
        row.feature_mask = record.feature_mask
        # Written unconditionally, including None. The stamp belongs only on
        # rows that are actually in service:
        # a device taken out of service keeps its name, calibration and NV
        # goals, but a lingering commissioned_at makes it look in-service to
        # every date-filtered query. Guarding these on "is not None" meant the
        # record could clear a stamp that the row then kept forever.
        row.commissioned_at = commissioned_dt
        row.commissioned_by = record.commissioned_by
        db.commit()
    else:
        # Create new row
        new_row = NodeModel(
            node_id=record.node_id,
            device_id=record.device_id,
            name=record.name,
            is_detached=record.is_detached,
            nv_config=record.nv_config,
            feature_mask=record.feature_mask,
            commissioned_at=commissioned_dt,
            commissioned_by=record.commissioned_by,
        )
        db.add(new_row)
        db.commit()


def _flush_property_sync(db: Session, key: str, record: PropertySyncSnapshot | None) -> None:
    """Write one node's properties out as rows, in a single transaction.

    The snapshot is the whole truth for that node, so a property missing
    from it is a property that was cancelled or pruned — its row goes too.
    Exactly one commit per call, whatever the row count: this is the reason the
    Store record is per-node rather than per-property.
    """
    from src.core.shared.clock import now
    from src.infrastructure.persistence.models.property_sync_model import PropertySyncModel

    if record is None:
        db.query(PropertySyncModel).filter_by(node_id=key).delete()
        db.commit()
        return

    existing = {(r.feature_set, r.prop): r for r in db.query(PropertySyncModel).filter_by(node_id=key).all()}
    stamp = now().replace(tzinfo=None)
    seen: set[tuple[str, str]] = set()

    for feature_set, props in record.entries.items():
        for prop, entry in props.items():
            seen.add((feature_set, prop))
            row = existing.get((feature_set, prop))
            if row is None:
                row = PropertySyncModel(node_id=key, feature_set=feature_set, prop=prop)
                db.add(row)
            row.desired = entry.desired
            row.reported = entry.reported
            row.sync_status = entry.sync_status
            row.undo_value = entry.undo_value
            row.queued_at = entry.queued_at
            row.source_kind = entry.source_kind
            row.source_subsystem = entry.source_subsystem
            row.auto_captured = entry.auto_captured
            row.updated_at = stamp

    for gone in set(existing) - seen:
        db.delete(existing[gone])

    db.commit()
