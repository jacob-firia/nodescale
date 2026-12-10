# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Ports for the multicast FOTA context. Structural Protocols; adapters live outside core."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from datetime import datetime
    from pathlib import Path

    from src.core.mfota.entities import Campaign, MulticastMesh, Update


class MfotaTransportPort(Protocol):
    """The multicast datagram path to each mesh, and the advertisement clock beside it."""

    def meshes(self) -> list[MulticastMesh]:
        """The meshes a campaign can send on, the gateway's first mesh first."""
        ...

    async def send(self, mesh_id: str, datagram: bytes) -> None:
        """Send one campaign datagram to every node on ``mesh_id``."""
        ...

    def seconds_since_advertisement(self, mesh_id: str) -> float | None:
        """Seconds since the gateway last advertised on ``mesh_id``, or None if it never has."""
        ...


class CampaignRepoPort(Protocol):
    def load_latest(self) -> Campaign | None:
        """The most recent campaign, stopped or not."""
        ...

    def save(self, campaign: Campaign) -> None: ...


class UpdateRepoPort(Protocol):
    def load_latest(self) -> Update | None:
        """The most recent multicast update, finished or not."""
        ...

    def save(self, update: Update) -> None: ...


class ImageLibraryPort(Protocol):
    """The firmware library the TFTP rollouts serve from."""

    def get_firmware_path(self, processor: str, version: str) -> Path | None: ...


class RolloutMembershipPort(Protocol):
    def get_active_node_ids(self) -> set[str]:
        """Nodes held by a non-terminal Rollout."""
        ...


class LinkHealthPort(Protocol):
    """The guardrail observables: what a campaign costs everything else on the mesh."""

    def poll_success(self, mesh_id: str, since: datetime, until: datetime | None = None) -> float | None:
        """Poll success of ``mesh_id``'s nodes over ``[since, until)``, 0..1, or None with no polls."""
        ...

    async def tx_duration(self, mesh_id: str) -> int | None:
        """The mesh's border router's transmit time (wsbrd's TxDuration), or None when it reports none."""
        ...
