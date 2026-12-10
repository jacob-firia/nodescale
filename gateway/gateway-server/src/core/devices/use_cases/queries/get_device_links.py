# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device's links, the active one first (``src/mesh/device_links.py``)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.devices.schemas.link_schemas import DeviceLinkView

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.mesh.device_links import MeshLink


def _at(epoch: float | None) -> datetime | None:
    return datetime.fromtimestamp(epoch, tz=UTC) if epoch else None


def get_device_links(links: Iterable[MeshLink], last_answer: float | None) -> list[DeviceLinkView]:
    """Each link as served; the active link's last-heard is ``last_answer`` when the device has answered since."""
    return [
        DeviceLinkView(
            mesh=link.mesh_id,
            link_mac=link.link_mac,
            address=link.address,
            active=link.active,
            last_heard=_at(max(filter(None, (link.last_heard, last_answer))) if link.active else link.last_heard),
        )
        for link in links
    ]
