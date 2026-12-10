# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Which BLE tags the tagctl set reports (firmware/docs/TheoryOfOps.md 7.3).
# Plain Python, so the host tests run it as is; tags.py feeds it from
# nodescale.ble and writes what it chooses into the set. Times are
# time.ticks_ms(), compared with ticks_diff: a tag older than its timeout is
# dropped each second, long before ticks' 2**29 ms of reach.
from time import ticks_diff


# The most tags seen holds: three times the 8 tagctl reports, so overflow
# still shows, and its table stays one small allocation (232 B on the node at
# 24, where 128 tags in range would take about 1 KB in one piece, the heap
# guard's floor: heap_guard.h).
SEEN_MAX = 24


def heard(seen, window, now_ms, thresh_dbm, cap=SEEN_MAX):
    """Fold one scan window into seen: {mac: (rssi, last_ms)}, at most cap
    tags: with it full, a new tag stronger than the weakest replaces it, and
    a weaker one is left out (the strongest are what select() reports).

    window    nodescale.ble's tuple of (id, count, rssi_last, rssi_max, ref_rssi,
              mfg_rsvd, mfg, addr) tuples
    A beacon whose strongest report in the window is below thresh_dbm is out
    of range and ignored. The MAC is the advertiser's address as tagctl
    carries it, the low 48 bits of a uint64 with the address's last byte on
    top (as tagctl reports it).
    """
    for b in window:
        rssi_max, addr = b[3], b[7]
        if rssi_max < thresh_dbm:
            continue
        mac = 0
        for byte in reversed(addr):
            mac = (mac << 8) | byte
        if mac not in seen and len(seen) >= cap:
            weakest = None
            for m, (r, _) in seen.items():
                if weakest is None or r < seen[weakest][0]:
                    weakest = m
            if seen[weakest][0] >= rssi_max:
                continue
            del seen[weakest]
        seen[mac] = (rssi_max, now_ms)


def select(seen, now_ms, timeout_s, max_tags):
    """Drop tags not heard for timeout_s, and choose what to report.

    Returns (macs, rssis, overflow): the strongest max_tags tags, strongest
    first, and whether more were in range than the set holds.
    """
    limit = timeout_s * 1000
    for mac in [m for m, (_, t) in seen.items() if ticks_diff(now_ms, t) > limit]:
        del seen[mac]
    ranked = sorted(seen.items(), key=lambda kv: -kv[1][0])
    chosen = ranked[:max_tags]
    return [m for m, _ in chosen], [float(r) for _, (r, _) in chosen], len(ranked) > max_tags
