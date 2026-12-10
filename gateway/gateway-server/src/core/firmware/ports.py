# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Port interfaces for the firmware context.

FirmwareProviderPort — read-only access to firmware binary storage.
FirmwareRolloutRepoPort — persistence for rollout records.

These are structural Protocols: any object whose methods match the
signatures satisfies the port without inheriting from it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional, Protocol, runtime_checkable

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path


@runtime_checkable
class FirmwareProviderPort(Protocol):
    """Read-only access to firmware binary storage for OTA updates.

    Mirrors FirmwareProvider in src.core.firmware.firmware_provider.
    Adapters: FilesystemFirmwareProvider, InMemoryFirmwareProvider.
    """

    def get_available_versions(self, processor: str) -> list[str]:
        """Return available firmware version strings for *processor*."""
        ...

    def has_firmware(self, processor: str, version: str) -> bool:
        """Return True if *version* exists for *processor*."""
        ...

    def get_firmware_path(self, processor: str, version: str) -> Optional[Path]:
        """Return filesystem path to the firmware file, or None."""
        ...

    def get_firmware_size(self, processor: str, version: str) -> Optional[int]:
        """Return file size in bytes, or None if unavailable."""
        ...

    def get_firmware_mtime(self, processor: str, version: str) -> Optional[datetime]:
        """Return UTC last-modified datetime, or None if unavailable."""
        ...

    def delete_firmware(self, processor: str, version: str) -> bool:
        """Delete *version* for *processor*. Return True if it existed."""
        ...


@runtime_checkable
class FirmwareRolloutRepoPort(Protocol):
    """Persistence for firmware rollout records.

    Adapters: FirmwareRolloutRepository (SQLAlchemy-backed).

    Returns are typed `Any` rather than `FirmwareRollout` because that
    ORM class lives in src/infrastructure/persistence/models/ — outside
    core's allowed import surface. A core-owned domain record would let
    these annotations tighten.
    """

    def get_active_rollouts(self) -> list[Any]:
        """Return all rollout records with status in pending/active/paused."""
        ...

    def get_by_id(self, rollout_id: str) -> Optional[Any]:
        """Return the rollout record for *rollout_id*, or None."""
        ...

    def create_rollout(self, rollout_id: str, **kwargs: Any) -> Any:
        """Persist a new rollout record and return it."""
        ...

    def finalize_rollout(self, rollout_id: str, *, status: str, finalized_at: datetime) -> None:
        """Update *rollout_id* with terminal *status* and *finalized_at*."""
        ...


@runtime_checkable
class RolloutExclusionPort(Protocol):
    """Another engine that holds nodes' ``fw*set`` goals, which a rollout must not overwrite.

    Adapter: the multicast FOTA campaign service, which holds its enrolled nodes
    while a campaign runs or is paused and releases them when it stops.
    """

    def held_node_ids(self) -> set[str]:
        """Nodes a rollout must refuse right now."""
        ...
