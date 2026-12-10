# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The data model.

Native, in ``firmware/node/mp/modnodescale_dm.c``
(``TheoryOfOps.md`` 5.3 to 5.5).

A *feature set* is named by its generated module
(``from nodescale_features import envsns``, see :mod:`nodescale_features`), a
property by its key constant (``envsns.AIR_TEMP``), an alarm by its ID
constant (``envsns.ENVSNS_ALM_TEMP_HIGH``).

A *feature set* must be registered before any other call names it; until
then those calls raise ``ValueError: <set> is not registered``.

The contract the gateway relies on: an application writes only properties
the gateway does not write (``READ`` access), and only in *feature sets* it
registered (or took over).
"""

from types import ModuleType, TracebackType
from typing import Any, Callable

class Batch:
    """The context manager :func:`batch` returns.

    A name for editors only: the native type is ``batch``, and ``nodescale.dm``
    does not export it. One object, the same for every call. Holds nest: each ``with`` takes the
    lock once more and releases it once at its end.
    """

    def __enter__(self) -> "Batch":
        """Take the data model's lock."""

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Release the lock."""

def register(set: ModuleType, *, take_over: bool = False) -> str:
    """Register a *feature set* with the core, from its module's ``SCHEMA``.

    The core builds the *feature set* in its 8 KB data-model pool, then
    restores its ``RW_NV`` properties from NV. The result says what happened:

    ``"new"``
        The first registration since boot.
    ``"same"``
        Already registered with this schema (a soft restart): the values are
        kept as they are, and nothing is restored.
    ``"updated"``
        Registered with another schema (a new bundle changed the *feature
        set*): values whose key, type and length are unchanged are kept, the
        rest start from their init values, and ``RW_NV`` values are restored.
    ``"taken"``
        ``take_over=True`` for ``pwr``, the one core *feature set* an
        application may take over; from then the core writes none of it. The
        schema must match the core's property for property.

    A registered *feature set* takes no bit in the node's feature mask: the
    gateway sees it from the moment it is registered.

    :param set: the *feature set*'s generated module, such as
        ``nodescale_features.envsns``.
    :param take_over: take over a core *feature set* (only ``pwr``).
    :raises ValueError: when the *feature set* is not one the core knows (one
        new since this core was built needs a core release); when it is
        another core *feature set* (its module's ``SCHEMA`` is ``None``, or it
        is not ``pwr``), or ``take_over`` names one that is not a core
        *feature set*; when the pool is full or 8 application *feature sets*
        are already registered; or when an ``RW_NV`` property falls outside
        the NV layout. The message names the *feature set* and the reason.
    """

def get(set: ModuleType, prop: int) -> Any:
    """Read a property.

    Of any registered *feature set*, the core's included: an application
    reads ``nodescale_features.node``'s ``commissioned``, ``lat`` and ``lon``
    as it reads its own.

    :returns: ``bool``, ``int`` or ``float`` for a scalar; a ``list`` for an
        array (as long as its count says); ``bytes`` for a byte string;
        ``str`` for text (up to its first NUL).
    :raises ValueError: when the *feature set* is not registered, or has no
        property ``prop``.
    """

def set(set: ModuleType, prop: int, value: Any) -> None:
    """Write a property of the application's own *feature set*.

    A *feature set* the application registered (or took over), and a
    ``READ`` property, or an ``RW`` one: a command the gateway writes, which
    the application resets once it has acted on it (``API_VERSION`` 13; on
    12 and below an ``RW`` property raises). Never ``RW_NV``: that is the
    gateway's configuration, which firmware does not write. The gateway
    sends an ``RW`` write once, takes the reply as done, and expects the
    node to reset the command, so it never re-sends one. A reset could
    therefore overwrite a new command that landed after the one acted on:
    reset only the value acted on, inside ``with dm.batch():`` (a gateway
    write cannot land within it)::

        with dm.batch():
            if dm.get(myset, myset.SELF_TEST) == acted:
                dm.set(myset, myset.SELF_TEST, 0)

    - An integer is range-checked for the property's C type; a ``uint64``
      takes the value's 64 bits unsigned.
    - A float is stored as single precision.
    - A bool takes any truthy value.
    - An array takes a sequence, and its length becomes the array's.
    - A byte string takes ``bytes`` (or another buffer), up to its capacity.
    - Text takes a ``str`` shorter than the property, with no NUL in it.

    :raises ValueError: for an ``RW_NV`` property
        (``<set>.<prop> is the gateway's to write``); for a core *feature
        set* (``the core owns <set>``); for an integer out of range for the
        property's type; for a sequence, byte string or text longer than the
        property; and as :func:`get` does.
    :raises TypeError: for a non-integer where an integer is needed.
    :raises OverflowError: for an integer past 64 bits.
    """

def batch() -> Batch:
    """Hold the data model's lock across a block: ``with dm.batch():``.

    A poll never sees the values half-updated. A poll that arrives meanwhile
    is answered busy and retried within 3 s; holds over 50 ms are counted
    (``dm`` at the console). Keep it to a few :func:`set` and
    :func:`alarm_set` calls, and never wait inside it. A soft restart
    releases a hold the unwinding skipped.
    """

def alarm_set(set: ModuleType, alarm_id: int, active: bool) -> None:
    """Raise or clear one alarm of a *feature set* the application owns.

    Keeps the alarm quartet (``alarm``, ``alarms_active``, ``alarms_rtn``,
    ``alarms_ack``) consistent: an alarm that clears moves to ``alarms_rtn``,
    one that rises again leaves it, and ``alarm`` follows. The gateway's
    ``alarms_ack`` is applied by the core.

    :param alarm_id: 0 to 63, an ID constant of the *feature set*'s module.
    :param active: raised when truthy, cleared otherwise.
    :raises ValueError: when the *feature set* has no alarm quartet, the ID is
        out of range, or the core owns the *feature set*.
    """

REFUSED_ERROR: int
"""253: a :func:`validate` callback raised, or returned neither ``None`` nor
an application code. Remembered, as an application's refusal is."""

REFUSED_BUSY: int
"""254: the application did not answer within 2 s. Not remembered: the
gateway's next poll asks again."""

REFUSED_NO_APP: int
"""255: no application is running, or it has not called :func:`validate`
for the group since it started. Not remembered."""

def validate(
    set: ModuleType,
    callback: Callable[[dict[int, Any], dict[int, Any]], int | None] | None,
    props: list[int] | tuple[int, ...] | None = None,
) -> None:
    """Have the application approve a gateway write to a group of properties
    as a whole, before any of it takes effect (``API_VERSION`` 15).

    For a tuple that is only meaningful together, such as an alarm band (a
    low and a high threshold): a write that changes part of the group is
    checked against the rest, and is applied whole or not at all.

    A gateway write that touches the group is held aside, not applied. The
    core calls ``callback(candidate, current)`` in the VM, each a ``dict``
    of the whole group by property key: ``candidate`` the values the group
    would have, ``current`` the values it has. The callback returns ``None``
    to accept, or an integer from 1 to 239 to refuse, the application's own
    code. Accepted, the group is applied at once and committed to NV, and
    :func:`on_written` runs as for any write. Refused, the group keeps its
    values, the core logs the refusal with the code, and reports
    ``app.wrRefused`` (the *feature set*'s key, the code, a sequence number)
    so the gateway can show it. A refused candidate is remembered: the
    gateway re-sends a desired value on every poll, and the same values are
    refused again without asking. A different one is asked about.

    The callback runs like :func:`on_written`: in the VM, between the
    application's own code. It must be short and must not wait; it must not
    call :func:`set` or :func:`batch`. An exception refuses the write with
    :data:`REFUSED_ERROR`, and is logged with a count. A write that arrives
    while one is waiting for its answer replaces it, and the earlier answer
    is dropped. A write that leaves the group as it is applies without
    asking. Writes to properties outside every group apply at once, as
    before, in the same poll.

    The groups outlive the application, as the *feature set* does: after a
    soft restart a write to a group is refused with :data:`REFUSED_NO_APP`
    until the application registers the *feature set* again. That
    :func:`register` drops the groups no application has validated since the
    restart, so an application that no longer calls ``validate`` gets plain
    writes. A refusal is remembered until the group accepts a write or is
    validated again. Register the *feature set* and validate its groups in
    one ``with dm.batch():``, so no gateway write can land between them (the
    batch answers a poll busy, and the gateway retries)::

        with dm.batch():
            dm.register(envsns)
            dm.validate(envsns, check_band, (envsns.TEMP_LOW, envsns.TEMP_HIGH))

    :param set: a *feature set* the application registered.
    :param callback: ``callback(candidate, current) -> int | None``; ``None``
        removes the group (named exactly as it was validated), and its
        writes apply at once again.
    :param props: the group, property keys of ``set``; ``None`` for every
        ``RW_NV`` scalar of ``set``. Each must be an ``RW_NV`` scalar (not
        an array, byte string or text), in no other group. Calling again
        with the same group replaces its callback.
    :raises ValueError: when the *feature set* is not registered or is a core
        one; when a property is not in it, is not an ``RW_NV`` scalar, or is
        in another group; when ``props`` is empty; when 4 groups already
        exist; when the data-model pool has no room for the group's held
        values.
    :raises TypeError: when ``callback`` is neither callable nor ``None``.
    """

def on_written(set: ModuleType, callback: Callable[[ModuleType], Any] | None) -> None:
    """Call ``callback(set)`` after the gateway writes any property of ``set``.

    The callback runs in the VM after the core has committed the write (to
    NV for ``RW_NV``). One callback per *feature set*; ``None`` removes it. A
    write the console's ``dm <set> <prop> <value>`` makes takes the same path.
    A write to a :func:`validate` group runs it once the application has
    accepted it, and never for one refused.

    The gateway re-sends a desired value on every poll until the node reports
    it back, so **the callback must be idempotent**. To wake an ``asyncio``
    task, set an ``asyncio.ThreadSafeFlag``: an ``Event`` set here waits for
    asyncio's current timeout. An exception is logged with a count, and the
    application keeps running.

    :raises TypeError: when ``callback`` is neither callable nor ``None``.
    :raises ValueError: when the *feature set* is not registered.
    """
