# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Transport-error classification helpers for the mesh slice.

aiocoap.tokenmanager.dispatch_error wraps OSError in NetworkError;
NetworkError.__str__ returns 'Network error: NetworkError', stripping
the errno from str(exc). The original OSError lives in __cause__.

stuck_transport_errno walks the cause chain and returns the errno of
any OSError that indicates a stuck CoAP transport. Any of them arms the
gateway's fast post-ICMP reader check, and each is recorded against its
node; none of them resets the transport by itself.
"""

from __future__ import annotations

import errno as _errno

STUCK_TRANSPORT_ERRNOS: frozenset[int] = frozenset(
    {
        _errno.ECONNREFUSED,  # node CoAP port closed (post-restart stale)
        _errno.EHOSTUNREACH,  # Wi-SUN route gone stale
        _errno.ENETUNREACH,  # local routing broken
        _errno.EBADF,  # socket fd closed under us
    }
)

#: The errnos that mean the host has no route to the node. When every node
#: polled in a cycle fails with one of these, the gateway has lost its path to
#: the mesh rather than to any one node.
NO_ROUTE_ERRNOS: frozenset[int] = frozenset({_errno.ENETUNREACH, _errno.EHOSTUNREACH})


def stuck_transport_errno(exc: BaseException) -> int | None:
    """Return the errno of an OSError in the __cause__/__context__ chain
    that indicates a stuck CoAP transport, or None if no such errno is
    found.
    """
    visited: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in visited:
        visited.add(id(cur))
        if isinstance(cur, OSError) and cur.errno in STUCK_TRANSPORT_ERRNOS:
            return cur.errno
        cur = cur.__cause__ or cur.__context__
    return None
