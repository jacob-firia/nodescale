# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Symptom-driven health check for the CoAP socket receive queue.

Detects the reader-death failure mode: the asyncio loop stays healthy but
the CoAP read path stops draining the UDP socket, so the kernel receive
queue fills monotonically (zero drain) until the buffer overflows and every
inbound response is dropped. The queue depth is a direct, cheap proxy for
"the socket reader is alive" — no aiocoap internal state required. Without
this check the only detector is several consecutive all-timeout poll cycles,
which takes many minutes of total fleet outage before recovery begins.

Two parts, split for testability:

- :func:`read_udp6_recvq_bytes` — the /proc sampler (Linux only; returns
  ``None`` on dev hosts without /proc or when no socket is bound).
- :class:`RecvqStallDetector` — the pure two-sample rule: stalled when this
  sample and the previous one are both at/above threshold and the queue did
  not shrink between them. A healthy reader drains bursts within
  milliseconds, so two consecutive above-threshold non-shrinking samples
  several seconds apart cannot occur in normal operation.
- :class:`RecvqGrowthProbe` — the same question asked *early*, for the
  one-shot check fired a few seconds after an ICMP error. It cannot use the
  absolute threshold: the ramp is a few hundred B/s on a large fleet,
  so ten seconds after the error the queue holds 3-4 KB and a 16 KB
  threshold is minutes away. Growth from a non-empty queue is the only
  signal available that early.

``MeshGateway._recvq_watchdog_loop`` owns the sampling cadence and the
recovery action (an immediate context reset).
"""

from __future__ import annotations

from pathlib import Path

PROC_NET_UDP6 = "/proc/net/udp6"


def read_udp6_recvq_bytes(port: int, proc_path: str = PROC_NET_UDP6) -> int | None:
    """Max receive-queue depth in bytes across UDP6 sockets bound to *port*.

    Parses ``/proc/net/udp6``: the ``local_address`` column is
    ``<32-hex-ip>:<4-hex-port>`` and the ``tx_queue:rx_queue`` column holds
    hex byte counts. Multiple rows can match one port (SO_REUSEPORT); the
    max is the conservative reading.

    Returns ``None`` when the proc file is unavailable (non-Linux dev host)
    or no socket is bound to the port — callers must treat that as "no
    evidence", never as "healthy".
    """
    try:
        with Path(proc_path).open() as f:
            lines = f.readlines()
    except OSError:
        return None

    want = f"{port:04X}"
    depths: list[int] = []
    for line in lines[1:]:  # skip header row
        fields = line.split()
        if len(fields) < 5:
            continue
        _addr, _, local_port = fields[1].partition(":")
        if local_port != want:
            continue
        _tx, _, rx = fields[4].partition(":")
        try:
            depths.append(int(rx, 16))
        except ValueError:
            continue
    return max(depths) if depths else None


class RecvqStallDetector:
    """Two-sample stall rule over successive receive-queue depth readings.

    Pure state machine — no clock, no I/O. The threshold is passed per
    observation so a dynamic-config change takes effect immediately.
    """

    def __init__(self) -> None:
        self._prev: int | None = None

    def observe(self, depth: int | None, threshold_bytes: int) -> bool:
        """Feed one sample; return True when the queue is stalled.

        Stalled = this sample and the previous one are both at/above
        *threshold_bytes* and the queue did not shrink between them.
        A ``None`` sample (sampler unavailable) clears the window.
        """
        prev = self._prev
        self._prev = depth
        if depth is None:
            return False
        return prev is not None and prev >= threshold_bytes and depth >= threshold_bytes and depth >= prev

    def reset(self) -> None:
        """Clear the sample window (used after a recovery action fires)."""
        self._prev = None


class RecvqGrowthProbe:
    """Two-sample *growth* rule for the fast post-ICMP reader check.

    Pure state machine, same shape as :class:`RecvqStallDetector` and used
    for a different question. The stall detector asks "is the queue deep and
    not draining?", which is the right question when the only evidence is the
    queue itself. This one asks "is the queue climbing from a standing
    start?", which is answerable within seconds of a *known* triggering event
    — an ICMPv6 error — and is therefore only trustworthy in that context.

    Deliberately strict (``second > first``, and ``first`` must be non-zero):
    a live reader empties the queue between samples, so on a healthy socket
    the first sample is almost always 0 and the rule cannot fire. The caller
    is expected to add the other half of the evidence — that no datagram has
    been successfully received since the error — before acting.
    """

    def __init__(self) -> None:
        self._first: int | None = None

    def arm(self) -> None:
        """Discard any previous sample; the next one starts a fresh pair."""
        self._first = None

    def observe(self, depth: int | None) -> bool:
        """Feed one sample; return True when this pair shows growth.

        A ``None`` sample (sampler unavailable — non-Linux dev host, no
        socket bound) is "no evidence" and clears the pair, exactly as in
        :class:`RecvqStallDetector`.
        """
        first, self._first = self._first, depth
        if first is None or depth is None:
            return False
        return first > 0 and depth > first
