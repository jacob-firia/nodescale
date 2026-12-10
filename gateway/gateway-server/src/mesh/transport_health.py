# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What the mesh transport tells the diagnostics about its own health.

The diagnostics, the gateway status and the reset-history route read the
shared CoAP socket's state and the UDP6 listener's through these snapshots,
which ``MeshService`` builds (``MeshDiagnosticsPort`` in
``src/core/observability/ports.py``). They never read the transport's
objects, so a renamed attribute there fails the mesh's own build of the
snapshot instead of turning silently into ``None`` in a reader.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class StuckNode:
    """A node whose CoAP transport keeps failing with a stuck-transport errno."""

    device_id: str
    stuck_duration_sec: float
    errno: int


@dataclass(frozen=True)
class CoapTransportSnapshot:
    """The CoAP socket every mesh is polled over: its resets, failures and stuck nodes.

    ``last_context_reset`` is the epoch of the last reset, 0 when there has
    been none. ``context_resets`` and ``poll_failures`` are the transport's
    rings, oldest first; each entry is the dict the transport recorded.
    """

    context_reset_in_progress: bool
    context_reset_count: int
    last_context_reset: float
    last_reset_trigger: str | None
    context_resets: tuple[dict[str, Any], ...]
    poll_failures: tuple[dict[str, Any], ...]
    stuck_nodes: tuple[StuckNode, ...]
    registered_node_count: int


@dataclass(frozen=True)
class Udp6ListenerSnapshot:
    """The UDP6 listener nodes register on.

    ``bind`` is the ``(host, port)`` it listens on, ``None`` for a client.
    The two times are epochs, ``None`` until they first happen.
    """

    bind: tuple[str, int] | None
    listener_dead: bool
    listener_started_at: float | None
    last_registration_received_at: float | None
    send_failure_count: int
