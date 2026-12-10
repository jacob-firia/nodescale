# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The application's own NV records: small values that must outlive everything.

Native, in ``firmware/node/mp/modnodescale_nv.c``. ``API_VERSION`` 7.

The application has 256 keys, ``0`` to ``255``, each holding up to
:data:`MAX_SIZE` bytes. They live in NVM3 at the top of flash, so they
survive a soft restart, a reboot, a core update, a file system format and a
reinstall of the same pack's application. Use them for a calibration, a
counter or a learned value the node cannot rebuild and the gateway cannot
resend; anything larger or file-shaped goes in ``/data/<app>/``. Values are
bytes: pack numbers with ``struct``::

    import struct
    from nodescale import nv

    CAL = 0
    raw = nv.get(CAL)
    offset, gain = struct.unpack("<ff", raw) if raw else (0.0, 1.0)
    ...
    nv.put(CAL, struct.pack("<ff", offset, gain))

**Flash wears.** Each change is a flash write, and the core's own records
(the network's name and credentials among them) share the same 40 KB. A
:func:`put` of the value a key already holds writes nothing, so writing on
every pass is harmless when the value rarely changes; a value that changes
every pass should be written at most once every few minutes, on average.

**The node has one write budget**, shared by every pack's application, of
the flash bytes NVM3 writes: a record's bytes rounded up to 4 plus an 8-byte
header, 8 for a :func:`delete`, nothing
for an unchanged :func:`put` or the delete of a key with no record. It
refills at 900 B an hour and holds up to 8 KB, the start-up burst; past it
:func:`put` and :func:`delete` raise ``EIO``, as a full store does, and
``app.nvBudgetRefused`` counts the refusals. A reset keeps what is left,
with no refill for the time across it; power-on starts it full.

**The keys belong to one pack**, as the application's ``RW_NV`` properties
do: a key may mean something else to another pack's application. An
application of another pack, on its trial after an install, has an empty
store from its first second, and reads and writes it as usual; the core
keeps those records apart until the trial passes. Then the old pack's
records are deleted and the trial's become the keys' records. A trial that
fails drops them, so a rollback finds the installed pack's records as they
were. A trial of the same pack's application reads and writes the installed
records, and a rollback does not undo its writes. A trial of another pack
keeps about 1 KB of NVM3 free for its pass to move its records in: a
``put()`` that would take that room raises ``EIO``, as a full store does.
A rewrite no larger than the record it replaces, or a record written back
after its delete, never takes it, unless the core's own records grew
meanwhile.
A safe hold (``/apps/hold``) reads its pack's records, those of a pass not
yet moved in among them; one of another pack sees none, and its ``put()``
and ``delete()`` raise ``EACCES``.
"""

KEYS: int
"""How many keys there are: ``256``. A key is ``0`` to ``KEYS - 1``."""

MAX_SIZE: int
"""The most bytes one key holds: ``254``."""

def get(key: int) -> bytes | None:
    """The bytes ``key`` holds, or ``None`` when it holds none.

    During a trial of another pack's application, what that trial wrote.

    :raises ValueError: when ``key`` is outside ``0`` to ``255``.
    :raises OSError: ``EIO`` when the record cannot be read.
    """

def put(key: int, value: bytes | bytearray | memoryview) -> None:
    """Keep ``value`` under ``key``, replacing what it held.

    The write is done when the call returns; a reset after it keeps the
    value. When ``key`` already holds exactly ``value``, nothing is written.

    :param value: 1 to :data:`MAX_SIZE` bytes.
    :raises ValueError: when ``key`` is outside ``0`` to ``255``, or ``value``
        is empty or longer than :data:`MAX_SIZE`.
    :raises TypeError: when ``value`` is not bytes-like.
    :raises OSError: ``EIO`` when the write fails (NVM3 full, the node's
        write budget spent, or, on a trial of another pack, the room its pass
        needs); ``EACCES`` in a safe hold of another pack than the records'.
    """

def delete(key: int) -> None:
    """Forget what ``key`` holds. A key that holds nothing is not an error.

    :raises ValueError: when ``key`` is outside ``0`` to ``255``.
    :raises OSError: ``EIO`` when the delete fails or the node's write budget
        is spent; ``EACCES`` in a safe hold of another pack than the records'.
    """

def keys() -> list[int]:
    """The keys that hold a value, in ascending order.

    During a trial of another pack's application, those that trial wrote.
    """
