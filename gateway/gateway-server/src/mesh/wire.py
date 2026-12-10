# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Where the gateway and a node meet on the mesh: the group and the ports, in a module that imports nothing.

The node's firmware sets the same numbers in C (``firmware/core/node_proto.h``,
``coap_server.h`` and ``ota/mfota_rx.h``); ``tests/unit/mesh/test_wire.py`` holds the two
equal. The gateway, its command-line client and the mock mesh read them from here.
"""

#: The realm-local all-nodes group: the advertisement and the multicast firmware fragments go to it.
ALL_NODES = "ff03::1"
#: Gateway to nodes, to ALL_NODES: the advertisement.
ADVERTISE_PORT = 2112
#: Node to gateway: registration.
REGISTER_PORT = 2113
#: Gateway to nodes, to ALL_NODES: multicast firmware fragments.
MFOTA_PORT = 2114
#: Each node's CoAP server, which the gateway's RPCs reach.
COAP_PORT = 5683
