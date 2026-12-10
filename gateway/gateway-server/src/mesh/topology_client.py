# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The parent-pointer routing-graph reader, and the in-memory tree the mock mesh draws.

``TopologyClient`` reads a mesh's routing graph as ranked parent lists
(``TopologyEntry``). Every adapter serves one (``BorderRouterAdapter.topology_client``);
what a border router keeps beside its graph (a transmit counter, routed nodes,
the running network name) is read through the adapter's own optional readers.
"""

import hashlib
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TYPE_CHECKING

from src.mesh.border_router.contract import TopologyEntry

if TYPE_CHECKING:
    from src.mesh.border_router.contract import TopologyMode


class TopologyClient(ABC):
    """Abstract base class for mesh topology retrieval."""

    @abstractmethod
    async def get_routing_graph(self, mode: "TopologyMode" = "cached") -> list[TopologyEntry]:
        """Retrieve current routing graph from the mesh network.

        ``mode`` is how fresh it must be (``contract.TopologyMode``); a stack
        whose whole graph is passive to read ignores it.

        Returns:
            List of TopologyEntry representing the routing tree.
        """

    @abstractmethod
    async def close(self) -> None:
        """Release resources."""


#: Nodes attached directly to the border router. More than one because a real
#: field has several, and code that sorts by depth should see more than one root.
MOCK_ROOT_COUNT = 3

#: Children per relay. 3 puts a 105-node fleet four tiers deep (3 / 9 / 27 / 66),
#: which is the shape a Wi-SUN field of that size actually forms.
MOCK_BRANCHING = 3

#: One node in every this-many leaves is a Limited Function Node.
_MOCK_LFN_EVERY = 5


def _stable_rank(device_id: str) -> int:
    """A number that belongs to this node and no other, forever.

    Deliberately not ``hash()``: string hashing is salted per process, so a
    gateway restart would re-roll every node's identity and the LFN flags with
    it. A digest is the same number in every process and every run.
    """
    return int.from_bytes(hashlib.blake2b(device_id.encode(), digest_size=8).digest(), "big")


class MockTopologyClient(TopologyClient):
    """In-memory topology for development/testing — a tree, not a star.

    Not a star, with every node a direct child of the border router: that would
    make three surfaces render perfectly and say nothing — the weak-links overlay
    would have no links to weigh, the problem list could never report "these
    devices are all behind that one", and the depth-ordered firmware rollout
    would have no depths to order. A star is not a simplification of a mesh; it
    is the one shape in which every question about a mesh has a trivial answer.

    The tree is arithmetic over the sorted node list — node at sorted position
    ``i`` hangs off position ``(i - MOCK_ROOT_COUNT) // MOCK_BRANCHING``. Two
    properties fall out of that, both of which matter more than the exact shape:

    **Stable.** The same registry gives the same graph on every poll, and a
    node's LFN flag comes from a digest of its own id, so it survives a restart
    (a random choice per call would flicker a node between Limited-Function and
    full-function while nothing about it changed).

    **Locally meaningful.** Sorted id order is field order in the generated
    scenarios — ``wp_000`` … ``wp_104`` walk the rows — so a parent and its
    children are physical neighbours and the map's mesh overlay draws short links
    instead of a cat's cradle across the site.

    Known limitation, deliberate: the graph is structural and does not model
    route withdrawal. A node the gateway has marked OFFLINE keeps its place in
    the tree, so its children still appear to route through a dark relay. Real
    ``wsbrd`` would drop it and the children would reparent. Modelling that needs
    online-ness in here, and nothing yet asserts on it — but a problem list that
    starts claiming "reparented" is the point at which this has to change.
    """

    def __init__(
        self,
        get_node_ipv6s: Callable[[], list[str]],
        *,
        root_count: int = MOCK_ROOT_COUNT,
        branching: int = MOCK_BRANCHING,
    ) -> None:
        """Initialize mock topology client.

        Args:
            get_node_ipv6s: Callable returning current list of node IPv6
                addresses. In mock mode these are MAC strings — the topology
                join indexes nodes by MAC as well as IPv6 for exactly that.
            root_count: How many nodes sit directly on the border router.
            branching: Children per relay.
        """
        self._get_node_ipv6s = get_node_ipv6s
        self._root_count = root_count
        self._branching = branching

    async def get_routing_graph(self, mode: "TopologyMode" = "cached") -> list[TopologyEntry]:  # noqa: ARG002 — in memory
        """Build the tree over whatever is currently registered."""
        ordered = sorted(self._get_node_ipv6s())
        if not ordered:
            return []

        # The last position that anything hangs off. Beyond it every node is a
        # leaf, which is where the LFNs are allowed to be.
        last_parent = (len(ordered) - 1 - self._root_count) // self._branching

        entries = []
        for index, node in enumerate(ordered):
            parents: list[str] = []
            if index >= self._root_count:
                parent_index = (index - self._root_count) // self._branching
                parents.append(ordered[parent_index])
                # A backup route, when the grandparent is a different node.
                # Wi-SUN lists parents by preference and the topology join is
                # documented to use only the first — in mock mode there was
                # never a second one for that rule to be right about.
                if parent_index >= self._root_count:
                    grandparent = ordered[(parent_index - self._root_count) // self._branching]
                    if grandparent != node:
                        parents.append(grandparent)

            is_leaf = index > last_parent
            entries.append(
                TopologyEntry(
                    node_ipv6=node,
                    # An LFN does not route for anyone, so only leaves may be
                    # one. A mock that parents children on an LFN describes a
                    # mesh that cannot exist.
                    is_leaf=is_leaf and _stable_rank(node) % _MOCK_LFN_EVERY == 0,
                    parent_ipv6_addrs=parents,
                )
            )
        return entries

    async def close(self) -> None:
        """No-op for mock client."""
