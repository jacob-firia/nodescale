# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node loopback addressing for the in-memory mock fleet.

Mirrors real hardware: each mock node is its own IPv6 ULA address on the single
well-known CoAP port (``wire.COAP_PORT`` = 5683), exactly like a real node
on the Wi-SUN mesh. The gateway then routes purely by the address a node
*registers from* — it never guesses a port from the node's name.

On the in-memory mesh bus (the runtime that the mock-mesh gateway and the whole
test suite use) this address is just a **routing key** in a dict — no socket is bound —
so it needs **no OS loopback provisioning** and behaves identically on Linux and
macOS/CI. It replaced a name->port / ``coap_port_base + index`` scheme, which
needed real loopback addresses and behaved differently across platforms.
"""

from __future__ import annotations

# All mock nodes share one ULA /64. Within it, each node gets a distinct host
# id, so every node is reachable at ``[fd00::<k>]:5683`` — one address per node,
# one shared port, just like the field.
MOCK_NODE_ADDR_PREFIX = "fd00::"


def mock_node_addr(global_index: int) -> str:
    """Return the ULA loopback address for the mock node at ``global_index``.

    ``global_index`` is the 0-based position of the node across the whole
    scenario. Node 0 -> ``fd00::1``, node 1 -> ``fd00::2``, and so on, so each
    node registers from — and is polled at — a distinct address on port 5683.

    The offset of ``+1`` keeps the host id non-zero (``fd00::0`` is the subnet
    anchor), and the value is a stable function of node identity, so a node's
    address is never reused across a runtime fleet swap (no proxy aliasing).
    """
    return f"{MOCK_NODE_ADDR_PREFIX}{global_index + 1}"
