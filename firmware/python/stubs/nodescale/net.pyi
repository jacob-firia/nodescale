# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node's network, read-only.

Native, in ``firmware/node/mp/modnodescale_net.c``
(``TheoryOfOps.md`` 5.6). The network is the core's: it is chosen in NV
over the CLI (``net use``), started before Python runs and kept whatever the
application does, so an application runs unchanged on Wi-SUN or Thread. What
an application may do is read it, and be told when it changes.

Two facts, read separately:

- the **link** (:func:`state`): whether this node is on the mesh;
- **registration** (:func:`registered`): whether the gateway has this node's
  registration and is polling it. The link comes first; registration follows
  the gateway's next advertisement and poll, and lapses when contact with the
  gateway is lost, with the link still up.

Every call here reads a value the core keeps; none waits.
"""

from typing import Callable

def state() -> str:
    """The link: ``"down"``, ``"joining"``, ``"routing"`` or ``"up"``.

    The same words as the console's ``net``. ``"up"`` is the mesh's own bar
    for healthy (Wi-SUN: operational; Thread: attached with a route to the
    border router); ``"routing"`` is attached but short of it. ``"down"``
    when no network is configured.
    """

def kind() -> str:
    """The configured network: ``"wisun"``, ``"thread"`` or ``"none"``.

    As ``app.json``'s ``"networks"`` names it. It changes only with ``net
    use`` and a reboot.
    """

def registered() -> bool:
    """Whether the gateway has this node's registration and is polling it.

    True once a gateway request has followed the node's registration, and
    only while contact holds. Current to within 5 s: the core re-checks it at
    each link change and on the network's tick.
    """

def gateway_status(out: list[int] | None = None, /) -> list[int] | tuple[int, int] | None:
    """The gateway's status word, and how long ago it arrived, into ``out``.

    ``out``, a list of 2 the caller keeps, filled with ``[word, age_ms]`` and
    returned: the status word from the last advertisement the node heard (an
    unsigned 64-bit integer) and the milliseconds since that advertisement,
    held at 2**30 - 1 (12.4 days) so it stays a small int. ``None``, ``out``
    untouched, until one has arrived since boot. Filling a list the caller
    keeps means a loop that reads it every tick allocates nothing; the list
    is the latest answer, so copy what must outlast the next call. Every
    advertisement carries the word, so ``age_ms`` is :func:`contact`'s
    advertisement age. The core does not interpret the bits: what they mean
    is between the application and its gateway (a site-wide condition the
    gateway broadcasts to every node, for one). A word is current only while ``age_ms`` is short; how
    short is the application's call. A word past 2**30 is a long int, a heap
    allocation at each read. ``API_VERSION`` 13; 16 fills ``out``. With no
    ``out`` it returns a new tuple, as 13 to 15 do; ``out`` must be a list
    (``TypeError`` for a tuple).
    """

def contact(out: list[int] | None = None, /) -> list[int] | tuple[int, int]:
    """The gateway's two contact clocks into ``out``: ``[advertisement_age_ms, request_age_ms]``.

    ``out``, a list of 2 the caller keeps, is filled and returned, as
    :func:`gateway_status` fills its own; each age is held at 2**30 - 1 ms.

    The gateway reaches a node two ways, which fail independently: a
    multicast advertisement about every 10 s, and unicast requests (its polls
    and commands) once per sweep of the fleet, minutes on a large site. Each
    clock is the milliseconds since that path was last heard, counted from
    boot until it first is. Judge "lost contact with the gateway" on both:
    ``min(contact(buf))`` is the time since the node last heard the gateway
    at all, the clock a comms-loss decision should read. An advertisement
    alone is routinely lost for minutes at depth on a mesh, so its age alone
    must not decide it. ``API_VERSION`` 13; 16 fills ``out``, and with no
    ``out`` returns a new tuple, as 13 to 15 do.
    """

def on_change(callback: Callable[[str, bool], None] | None, /) -> None:
    """Be told when the network changes.

    ``callback(state, rejoined)`` runs in the VM when the link changes state,
    when the node rejoins the mesh (``rejoined`` true, even if the state did
    not change), and when :func:`registered` changes (call it to see which).
    ``state`` is :func:`state` as the callback runs. Changes that arrive
    before the VM gets to them are merged into one call, so the callback sees
    where the network is, not each step on the way.

    One callback: a second call replaces the first, and ``None`` stops the
    calls. A soft restart releases it.

    :raises TypeError: when ``callback`` is neither callable nor ``None``.
    """
