# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How fast a multicast campaign may send on each mesh technology, and in what fragment size. Pure.

These are the defaults the gateway's firmware settings start from, and the
caps they are checked against; the settings live in this context and the
campaign (``core.mfota``) reads them, so the table lives here too.

A campaign sends on one mesh, and what that mesh can carry beside its polls
sets the rate. Multicast shares airtime with unicast, and the border router
drops unicast silently when multicast oversubscribes it, so a rate the mesh
cannot carry starves every poll before it loses a fragment. The default is a
rate that leaves polls at their normal latency through a whole pass, with
headroom for a larger mesh; the cap is where an
operator is plainly oversubscribing on purpose (firmware/docs/MulticastUpdate.md,
"Design choices").

Wi-SUN's limit is wsbrd's MPL, which sends multicast only in the broadcast
dwell and sends each fragment several times. Its default is 0.5 fragments a
second and its cap 4.

Thread's limit is the channel, not the node. A realm-local multicast costs
every fragment copies from the border router and from each router in range,
each copy many 802.15.4 frames, so the rate a mesh carries falls with the
routers in range of one another. Its default, 0.9 at 640 bytes, is the same
bytes a second as 0.5 at 1144; its cap is 3.6.

Both meshes default to 640-byte fragments, for reliability over speed. On
Thread, 6LoWPAN cannot mend one MPL copy with another, so a copy arrives only
if all its frames do, and a router out of the border router's hearing (a
hidden terminal, which a spread-out mesh is full of) collides with it at the
routers between them; a shorter copy survives that better. On Wi-SUN the
largest fragment that fits wsbrd's tunnel is 1144 (``TUNNEL_FRAG_SIZE``), but a
large packet is likelier to be lost at each hop past the first. The rate
counts fragments, because wsbrd's MPL limit does, so a Wi-SUN pass at 640
takes about 1.8 times as long as at 1144. The receiver holds at most
``MAX_FRAGS`` fragments, so a larger image takes larger ones
(``fragments.min_frag_size``).
"""

from __future__ import annotations

from dataclasses import dataclass

# The receiver's ceiling: a 1280-byte IPv6 datagram less IPv6, UDP and the
# fragment header, rounded down to the flash word the bootloader's write requires.
MAX_FRAG_SIZE = 1208

# The largest fragment for Wi-SUN. wsbrd tunnels a realm-local multicast inside an
# outer IPv6 header plus an MPL hop-by-hop header (48-64 bytes) before it reaches
# the air, so this keeps the outer packet within 1280 bytes with the largest MPL option.
TUNNEL_FRAG_SIZE = 1144


@dataclass(frozen=True)
class MeshPacing:
    """A mesh technology's send rate (the default an operator starts from, and the cap) and fragment size."""

    default_rate_pps: float
    max_rate_pps: float
    frag_size: int


WISUN_PACING = MeshPacing(default_rate_pps=0.5, max_rate_pps=4.0, frag_size=640)
THREAD_PACING = MeshPacing(default_rate_pps=0.9, max_rate_pps=3.6, frag_size=640)

PACING_BY_TECHNOLOGY = {"wisun": WISUN_PACING, "thread": THREAD_PACING}

#: The highest cap of any technology: the bound a request is checked against
#: before its mesh is known.
MAX_RATE_PPS = max(p.max_rate_pps for p in PACING_BY_TECHNOLOGY.values())


def pacing_for(technology: str) -> MeshPacing:
    """A mesh technology's default pacing; Wi-SUN's for any other."""
    return PACING_BY_TECHNOLOGY.get(technology, WISUN_PACING)
