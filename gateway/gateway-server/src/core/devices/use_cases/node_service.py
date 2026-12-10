# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node Service — StorePort-mediated node mutations."""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

from src.core.devices.exceptions import (
    NodeDecommissioningError,
    NodeNotFoundError,
)
from src.core.devices.node_queries import get_all_configs, get_config
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.set_commissioned import set_commissioned
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.core.devices.ports import (
        AuditLogRepoPort,
        CalibrationRepoPort,
        MeshServicePort,
        StorePort,
    )

log = logging.getLogger(__name__)


class NodeService:
    """Service layer for node mutations.

    The single write path for ``NodeConfig`` fields is ``store.put(NodeConfig, ...)``.
    Audit log writes go through :class:`AuditLogRepoPort` and calibration
    writes go through :class:`CalibrationRepoPort`, when a pack provides one.
    There is no long-lived
    ``Session`` shared with this class.
    """

    def __init__(
        self,
        store: StorePort,
        audit_log_repo: AuditLogRepoPort,
        calibration_repo: CalibrationRepoPort | None,
        mesh_service: MeshServicePort,
    ) -> None:
        """Initialize node service.

        Args:
            store: In-memory StorePort (single source of truth for NodeConfig).
            audit_log_repo: Repository for writing audit log entries.
            calibration_repo: Writer for the calibration readings a pack's
                commissioning wizard sends, from that pack; ``None`` records
                none of them.
            mesh_service: Needed because commissioning is a device-visible
                state, not a gateway-only flag — completing the wizard writes
                ``node.commissioned`` to the device through
                :func:`set_commissioned`.
        """
        self._store = store
        self._audit_log_repo = audit_log_repo
        self._calibration_repo = calibration_repo
        self._mesh_service = mesh_service

    # ---------------------------------------------------------------------
    # Mutations
    # ---------------------------------------------------------------------

    def decommission_node(self, node_id: str, decommissioned_by: str = "user") -> None:
        """Delete a node's record: remove from StorePort (and DB via flush callback).

        Despite the name, this is the *delete* leg of ``delete_device_fully``
        (its only caller, via ``decommission_device``) — the device leaves the
        system entirely. Taking a device out of service without destroying it
        is :func:`set_commissioned`, which is what "decommission" means in the
        product. Hence the audit action here is ``delete_node``: a reader
        of the log needs to tell "removed from the gateway" from "withdrawn
        from service", and until now both wrote the same action name.

        Args:
            node_id: Node identifier.
            decommissioned_by: User or system that deleted the node.

        Raises:
            NodeNotFoundError: If node doesn't exist.
            NodeDecommissioningError: If the operation fails.
        """
        config = get_config(self._store, node_id)
        if config is None:
            raise NodeNotFoundError(node_id)

        try:
            # Audit log first (so we still have the snapshot if anything fails after)
            self._audit_log_repo.write(
                action="delete_node",
                target=node_id,
                user=decommissioned_by,
                details={
                    "device_id": config.device_id,
                    "name": config.name,
                },
            )

            # Single write path — StorePort.delete fires the flush callback,
            # which removes the NodeModel row from DB.
            self._store.delete(NodeConfig, node_id, source="node_service")

            log.info(
                "Deleted node %s (device: %s) by %s",
                node_id,
                config.device_id,
                decommissioned_by,
            )
        except Exception as e:
            log.exception("Failed to delete node %s", node_id)
            raise NodeDecommissioningError(str(e)) from e

    def commission_node_complete(
        self,
        node_id: str,
        commissioned_by: str = "web-user",
        device_name: Optional[str] = None,
        readings: Optional[Mapping[str, Any]] = None,
    ) -> datetime:
        """Mark a node as commissioned (commissioning complete).

        Writes ``node.commissioned`` to the device and stamps
        ``commissioned_at`` and (optionally) ``name`` on the NodeConfig in
        the StorePort. The calibration writer a pack provides
        (:class:`CalibrationRepoPort`) adds what it records of ``readings`` to
        the audit row, and keeps them once the device is commissioned.

        Args:
            node_id: Node identifier.
            commissioned_by: User who commissioned the node.
            device_name: Optional new device name.
            readings: The fields a pack's model adds to the commissioning
                request, by field name.

        Returns:
            datetime when commissioned (UTC).

        Raises:
            NodeNotFoundError: If node doesn't exist.
        """
        config = get_config(self._store, node_id)
        if config is None:
            raise NodeNotFoundError(node_id)
        readings = readings or {}

        try:
            # Renaming is its own change, applied before the commissioning so
            # the audit row and the device write see the final name.
            if device_name is not None:
                self._store.put(
                    NodeConfig,
                    node_id,
                    replace(config, name=device_name),
                    source="node_service",
                )

            # The flag, the stamp, the device write and the audit row all
            # belong to set_commissioned — this method owns only the extra
            # things completing the wizard implies (the name and the
            # readings).
            extra_details: dict[str, Any] = {"device_name": device_name or config.name}
            if self._calibration_repo is not None:
                extra_details.update(self._calibration_repo.audit_details(readings))
            result = set_commissioned(
                self._store,
                self._mesh_service,
                node_id,
                commissioned=True,
                actor=commissioned_by,
                source=(SourceKind.OPERATOR, SourceSubsystem.COMMISSIONING_WIZARD),
                audit_log=self._audit_log_repo,
                extra_details=extra_details,
            )
            assert result.commissioned_at is not None  # set on the True path
            commissioned_at = datetime.fromtimestamp(result.commissioned_at, tz=UTC)

            # The readings live outside NodeConfig, with the pack's writer.
            if self._calibration_repo is not None:
                self._calibration_repo.write_readings(node_id, commissioned_by=commissioned_by, readings=readings)

            log.info(
                "Commissioned node %s (name: %s) by %s; device write %s",
                node_id,
                device_name or config.name,
                commissioned_by,
                result.device_write_status,
            )
        except NodeNotFoundError:
            raise
        except Exception:
            log.exception("Failed to commission node %s", node_id)
            raise
        else:
            return commissioned_at

    def update_node_name(
        self,
        node_id: str,
        name: str,
        updated_by: str = "user",
    ) -> None:
        """Update node name.

        Raises:
            NodeNotFoundError: If node doesn't exist.
        """
        config = get_config(self._store, node_id)
        if config is None:
            raise NodeNotFoundError(node_id)

        try:
            previous_name = config.name
            updated = replace(config, name=name)
            self._store.put(NodeConfig, node_id, updated, source="node_service")

            self._audit_log_repo.write(
                action="update_node_name",
                target=node_id,
                user=updated_by,
                details={
                    "previous_name": previous_name,
                    "new_name": name,
                },
            )

            log.info("Updated name for %s: '%s' -> '%s' by %s", node_id, previous_name, name, updated_by)
        except NodeNotFoundError:
            raise
        except Exception:
            log.exception("Failed to update name for %s", node_id)
            raise

    def update_node_detached(
        self,
        node_id: str,
        is_detached: bool,  # noqa: FBT001
        updated_by: str = "user",
    ) -> None:
        """Update node detached config mode.

        Raises:
            NodeNotFoundError: If node doesn't exist.
        """
        config = get_config(self._store, node_id)
        if config is None:
            raise NodeNotFoundError(node_id)

        try:
            previous_value = config.is_detached
            updated = replace(config, is_detached=is_detached)
            self._store.put(NodeConfig, node_id, updated, source="node_service")

            self._audit_log_repo.write(
                action="update_node_detached",
                target=node_id,
                user=updated_by,
                details={
                    "previous_is_detached": previous_value,
                    "new_is_detached": is_detached,
                },
            )

            log.info(
                "Updated detached mode for %s: %s -> %s by %s", node_id, previous_value, is_detached, updated_by
            )
        except NodeNotFoundError:
            raise
        except Exception:
            log.exception("Failed to update detached mode for %s", node_id)
            raise

    # ---------------------------------------------------------------------
    # Read helpers (StorePort-backed)
    # ---------------------------------------------------------------------

    def get_node_by_id(self, node_id: str) -> NodeConfig | None:
        """Return NodeConfig from the StorePort by id, or None if not found.

        A thin helper for callers that hold the service. Prefer the canonical
        ``get_config(store, node_id)`` for new code.
        """
        return get_config(self._store, node_id)

    def check_duplicate_name(self, name: str, exclude_node_id: Optional[str] = None) -> bool:
        """Return True if another NodeConfig has the same name (case-insensitive).

        Args:
            name: Name to check.
            exclude_node_id: Node ID to exclude from check (for updates).
        """
        target = (name or "").lower()
        for cfg in get_all_configs(self._store):
            if exclude_node_id is not None and cfg.node_id == exclude_node_id:
                continue
            if (cfg.name or "").lower() == target:
                return True
        return False
