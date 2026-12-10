# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device aggregate — domain types.

NodeIndex (bidirectional MAC ↔ node_id mapping),
DeviceType enum, and pure helper functions. No I/O.
"""

from __future__ import annotations

import logging
from enum import Enum

log = logging.getLogger(__name__)


class DeviceType(str, Enum):
    """The sentinel for a device of no registered kind.

    Kind names are **descriptive**: what the REST API serves as ``deviceType``
    and ``kind``. Every kind is a pack's, registered as a ``DeviceKind``
    (``rules/device_classification.py``) and named there by a plain string;
    this enum holds only ``UNKNOWN``.

    A kind's descriptive name may differ from the canonical short role name in
    the data model's ROLES, which is the wire contract shared with the
    firmware codegen; the kind table bridges the two rather than renaming
    either side. These values are what every API client reads, so changing one
    is a breaking change to the published surface.
    """

    UNKNOWN = "unknown"

    @classmethod
    def _missing_(cls, _value: object) -> DeviceType:
        """Resolve any other kind name to the UNKNOWN sentinel.

        A pack's kinds have no member here. Rather than raise ``ValueError``
        on such a value, this closed enum degrades it to ``DeviceType.UNKNOWN``,
        as Home Assistant writes ``unknown`` for state with no backing kind
        (fail-loud is reserved for missing *code*, not *state*). Code that
        needs a pack's kind compares the kind name, not this enum.
        """
        return cls.UNKNOWN


class NodeIndex:
    """Bidirectional index: device_id (MAC) <-> node_id.

    Maintained by commissioning workflows. Consulted by any code
    that needs to bridge the MAC-keyed registries with the
    node_id-keyed NodeConfig in the Store.

    Thread safety: single-threaded asyncio event loop, no locking needed.
    """

    def __init__(self) -> None:
        self._device_to_node: dict[str, str] = {}
        self._node_to_device: dict[str, str] = {}

    def link(self, device_id: str, node_id: str) -> None:
        """Establish a bidirectional link between device_id and node_id.

        If either side is linked to a different partner, that link is
        broken first.
        """
        # Break any existing links for either side
        old_wp = self._device_to_node.get(device_id)
        if old_wp is not None and old_wp != node_id:
            self._node_to_device.pop(old_wp, None)

        old_dev = self._node_to_device.get(node_id)
        if old_dev is not None and old_dev != device_id:
            self._device_to_node.pop(old_dev, None)

        self._device_to_node[device_id] = node_id
        self._node_to_device[node_id] = device_id

    def unlink_device(self, device_id: str) -> None:
        """Remove a device from the index."""
        node_id = self._device_to_node.pop(device_id, None)
        if node_id is not None:
            self._node_to_device.pop(node_id, None)

    def unlink_node(self, node_id: str) -> None:
        """Remove a node from the index."""
        device_id = self._node_to_device.pop(node_id, None)
        if device_id is not None:
            self._device_to_node.pop(device_id, None)

    def node_for(self, device_id: str) -> str | None:
        """Get the node_id linked to a device_id, or None."""
        return self._device_to_node.get(device_id)

    def device_for(self, node_id: str) -> str | None:
        """Get the device_id linked to a node_id, or None."""
        return self._node_to_device.get(node_id)

    def count(self) -> int:
        """Number of linked device-node pairs."""
        return len(self._device_to_node)

    def all_device_ids(self) -> list[str]:
        """All device_ids in the index."""
        return list(self._device_to_node.keys())
