# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The size limit both mesh RPC listeners apply, in a module that imports nothing.

The registration listener (``udp6_rpc``) and the CoAP RPC resource (``coap_rpc``) read the
limit from here. ``coap_rpc`` is used by the mock mesh and the simulated nodes, which must not
reach the gateway's error store, so it may not import ``udp6_rpc`` (which records to it).
"""

# The largest RPC request decoded, in bytes: the IPv6 minimum MTU. A node's
# request is a few dozen bytes and its reply at most 1024, while the CPU a
# crafted CBOR map costs to decode grows with the square of its size (keys
# that all hash alike), so a larger datagram is refused unread.
MAX_RPC_REQUEST_BYTES = 1280
