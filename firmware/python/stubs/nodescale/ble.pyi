# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""AltBeacon scanning and advertising.

Native, in ``firmware/node/mp/modnodescale_ble.c``
(``TheoryOfOps.md`` 7.3). The core runs neither scanning nor advertising
by itself: both are the application's, and stop when the VM restarts.

Each call waits in the VM task, 2 s at most, for the coprocessor that serves
BLE to answer. If it does not answer, the call raises ``OSError``
(``ETIMEDOUT``; ``EIO`` for another failure), and the core still applies the
setting once the coprocessor is back. BLE does not depend on the mesh: the
coprocessor serves it over the coprocessor link whichever mesh the node is on.

Windows wait in a one-window mailbox: a slow application loses windows rather
than queuing them (:func:`stats` counts them as ``dropped``).
"""

from typing import Any, Callable

def scan(
    enable: bool,
    *,
    mfg: int | None = None,
    prefix: bytes | None = None,
    window_ms: int = 1000,
    duty: int = 25,
) -> None:
    """Scan for AltBeacons, or stop scanning.

    Each window in which anything was heard reaches the :func:`on_beacon`
    callback. ``scan(False)`` stops, and ignores the other arguments.

    :param enable: start (or reconfigure) when true, stop when false.
    :param mfg: the manufacturer ID to match, 0 to 0xFFFF; ``None`` for any.
    :param prefix: the start of the 20-byte beacon ID to match, up to 20
        bytes; ``None`` for any.
    :param window_ms: how often to report, 100 to 60000 ms.
    :param duty: the percentage of the radio's time spent scanning, 1 to 100,
        which a Thread router gives up.
    :raises ValueError: for an argument out of range, or one the coprocessor refuses.
    :raises OSError: ``ETIMEDOUT`` when the coprocessor does not answer, ``EIO`` for
        another failure.
    """

def on_beacon(
    callback: Callable[[tuple[tuple[bytes, int, int, int, int, int, int, bytes], ...]], Any] | None,
) -> None:
    """Call ``callback(window)`` after each scan window in which anything was heard.

    ``window`` is a tuple of up to 24 tuples, one per beacon ID heard:
    ``(id, count, rssi_last, rssi_max, ref_rssi, mfg_rsvd, mfg, addr)``, with
    ``id`` 20 bytes, ``addr`` the advertiser's 6-byte address as received, and
    the RSSIs in dBm. ``None`` stops the calls. An exception in the callback
    is logged with a count, and the application keeps running.

    :raises TypeError: when ``callback`` is neither callable nor ``None``.
    """

def advertise(
    beacon_id: bytes,
    *,
    ref_rssi: int = -59,
    mfg_rsvd: int = 0,
    mfg: int = 0x005A,
    interval_ms: int = 1000,
    tx_dbm: int = 0,
) -> None:
    """Send one non-connectable AltBeacon, repeatedly, until :func:`advertise_stop`.

    :param beacon_id: exactly 20 bytes.
    :param ref_rssi: the RSSI at 1 m, -128 to 127 dBm.
    :param mfg_rsvd: the manufacturer's reserved byte, 0 to 255.
    :param mfg: the manufacturer ID, 0 to 0xFFFF; 0x005A is the one the
        asset tags in the field carry.
    :param interval_ms: the advertising interval, 20 to 10240 ms.
    :param tx_dbm: the transmit power, -30 to 20 dBm.
    :raises ValueError: for an argument out of range, or one the coprocessor refuses.
    :raises OSError: ``ETIMEDOUT`` when the coprocessor does not answer, ``EIO`` for
        another failure.
    """

def advertise_stop() -> None:
    """Stop advertising.

    :raises OSError: ``ETIMEDOUT`` when the coprocessor does not answer, ``EIO`` for
        another failure.
    """

def stats() -> dict[str, int]:
    """The scan's counters: ``{"windows": n, "dropped": n, "overflow": n}``.

    ``windows``: windows the VM took. ``dropped``: windows replaced before the
    VM took them (the VM was busy). ``overflow``: beacon IDs past the 24 a
    window holds.
    """
