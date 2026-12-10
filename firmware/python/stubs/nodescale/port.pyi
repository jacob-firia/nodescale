# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A board on the node's expansion header, reached through the coprocessor.

Native, in ``firmware/node/mp/modnodescale_port.c``
(``TheoryOfOps.md`` 7.4). The header's coprocessor UART, with RTS and CTS,
carries the coprocessor link's frames (``core/uart_rpc``: COBS with a CRC16) to and
from a board on the header, such as a power board's microcontroller.
The coprocessor relays them without reading them, so what the board answers is the
board's and the application's business; neither the coprocessor nor the core knows
its requests.

The board follows the coprocessor link's conventions: a request ``["name", [id,
*args]]`` gets one reply ``["re", [id, status, *results]]``, status 0 on
success, and an event ``["name", [*args]]`` carries no id. The core assigns
the ids, matches the replies and times requests out. Arguments and results
are CBOR: ``None``, ``bool``, ``int``, ``float``, ``str``, ``bytes``, and
lists, tuples and dicts of them, nested four deep at most; a request or a
reply is at most 1024 bytes.

The port stays open across coprocessor resets (the core reopens it), and closes, with
``on_event`` forgotten, when the VM restarts. The ``port`` command shows it and
sends a request by hand.
"""

from typing import Any, Callable

def open(baud: int = 921600) -> None:
    """Open the header UART at ``baud``, or change its rate.

    :param baud: 9600 to 921600.
    :raises ValueError: for a rate out of range.
    :raises OSError: ``ETIMEDOUT`` when the coprocessor does not answer.
    """

def close() -> None:
    """Close the header UART. Requests waiting fail with ``OSError``."""

def call(name: str, args: tuple | list = (), timeout_ms: int = 1000) -> list[Any]:
    """Send request ``name`` with ``args`` and wait for its reply.

    Waits in the VM task, holding the VM for the whole round trip; other
    callbacks and tasks wait meanwhile. ``call_async`` does not.

    :param name: the board's request name.
    :param args: the request's arguments after the id.
    :param timeout_ms: how long to wait for the reply, 1 to 10000 ms.
    :returns: the reply's results, after its id and status.
    :raises OSError: ``ETIMEDOUT`` when no reply comes in time; with a message
        when the port is not open or the coprocessor is not answering, or naming the
        status when the board answers with one other than 0.
    :raises TypeError: for an argument that is not a CBOR type.
    :raises ValueError: for a request longer than 1024 bytes or a reply the
        core cannot read.
    """

def call_into(out: list[Any], name: str, args: tuple | list = (), timeout_ms: int = 1000) -> list[Any]:
    """``call``, with the reply's results decoded into ``out`` in place.

    ``out`` is a list with one item for each result. A result that is a list
    decodes into the list already there when it has the same length, item by
    item, and a byte string into the ``bytearray`` already there when it has
    the same length; any other result replaces its item, a byte string as a
    new ``bytearray`` so that the next reply fits. So once ``out`` has a
    reply's shape, a reply of the same shape allocates nothing, which is how
    an application's steady state calls the board (a control tick's reads)::

        out = [[bytearray(2), bytearray(2)]]
        while True:
            port.call_into(out, "sock_xfer", req, 200)
            adc, status = out[0]

    :param out: where the results go; also returned.
    :returns: ``out``.
    :raises ValueError: when the reply has a different number of results than
        ``out`` has items; otherwise what ``call`` raises.
    :raises TypeError: when ``out`` is not a list.
    """

class Request:
    """A request ``call_async`` sent, its reply still to come or in.

    ``await`` it for what ``call`` returns, or the exception ``call`` raises;
    the application's other tasks run while it waits. The result is taken
    once: by ``await`` or by ``result()``. Its slot goes back to the core then,
    or when the object is collected, so a request dropped without either
    (a cancelled task) holds its slot until the next collection.
    """

    def __await__(self) -> Any: ...

    def done(self) -> bool:
        """Whether the reply, or the failure, is in and not yet taken."""

    def result(self) -> list[Any]:
        """The reply's results, as ``call`` returns them, without waiting.

        :raises OSError: ``EAGAIN`` before the reply is in; otherwise what
            ``call`` raises.
        :raises RuntimeError: when the result was already taken.
        """

def call_async(name: str, args: tuple | list = (), timeout_ms: int = 1000) -> Request:
    """Send request ``name`` with ``args`` and return without waiting.

    ``call`` holds the VM for the whole round trip; this one sends the request
    and returns a ``Request`` to ``await`` (``asyncio``), so the
    application's other tasks run meanwhile::

        import asyncio
        from nodescale import port

        async def poll():
            soc = (await port.call_async("soc", (), 200))[0]

    Two may wait at once.

    :param name: the board's request name.
    :param args: the request's arguments after the id.
    :param timeout_ms: how long the reply may take, 1 to 10000 ms.
    :returns: the request, to await. Awaiting it raises what ``call`` raises:
        ``ETIMEDOUT`` after ``timeout_ms``, the port not open, the coprocessor not
        answering, a status other than 0.
    :raises OSError: ``ENOBUFS`` when two requests are already waiting.
    :raises TypeError: for an argument that is not a CBOR type.
    :raises ValueError: for a request longer than 1024 bytes.
    """

def on_event(callback: Callable[[str, list[Any]], None] | None) -> None:
    """Call ``callback(name, args)`` for each event the board sends.

    Four events wait at most; an application slower than the board loses the
    rest. An exception in the callback is logged and the application keeps
    running.

    :param callback: the handler, or ``None`` to stop.
    """
