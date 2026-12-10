# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# tags: the tagctl set's BLE half, for any application whose role carries
# tagctl (TheoryOfOps.md 7.3): envsensor's, and a product's own.
# While the gateway has tagctl.scan_en set, scans for AltBeacon tags and
# reports the strongest in range; all the time, advertises the node's own
# AltBeacon, so a phone or another node can find it. The core runs neither:
# both stop with the application. An application lists "tags.py" and
# "tagsel.py" in app.json's "lib", imports tags (which registers tagctl) and
# runs tags.run() as an asyncio task.
from micropython import const
import asyncio
from time import ticks_ms
from nodescale import ble, dm, sys
from nodescale_features import tagctl
import tagsel

# The 4-byte organisation prefix of a beacon ID. TAG_ORG is the project's tag
# org ID: the one place it is set, and what asset tags are provisioned with
# (BeaconFormat.md). An application whose tags carry another org ID names it
# in run(tag_org=...). A node's own beacon carries FWP2, then its main SoC's
# EUI-64, so no tag scanner mistakes a node for a tag.
TAG_ORG = b"NSAT"
NODE_ORG = b"FWP2"
_ADVERTISE_MS = const(1000)
_SCAN_DUTY = const(25)          # percent of the radio's time; the rest stays Thread's
_POLL_MS = const(250)           # how soon a beacon window or a write is acted on
_PERIOD_MS = const(1000)        # and the pass without one

dm.register(tagctl)
seen = {}
org = TAG_ORG           # the prefix scanned for; run() may name another
applied_en = None       # the scan_en and scan_interval the coprocessor has
applied_ms = None
fault = False
overflow = False
published_empty = False   # the last publish reported no tags
# Set by a beacon window or a gateway write; run() polls it. A plain flag,
# not an asyncio wait: waiting on a ThreadSafeFlag, and wait_for's timeout,
# build objects on every wait, and this loop runs all the time.
pending = True


def on_beacon(window):
    global pending
    tagsel.heard(seen, window, ticks_ms(), dm.get(tagctl, tagctl.RSSI_THRESH))
    pending = True


def written(s):
    global pending
    pending = True   # scan_en or scan_interval may have changed


def apply_scan():
    global applied_en, applied_ms, fault
    en = dm.get(tagctl, tagctl.SCAN_EN)
    ms = max(100, dm.get(tagctl, tagctl.SCAN_INTERVAL))
    if en == applied_en and ms == applied_ms and not fault:
        return
    try:
        ble.scan(en, prefix=org, window_ms=ms, duty=_SCAN_DUTY)
        applied_en, applied_ms = en, ms
        ok = True
    except OSError:
        ok = False   # the coprocessor is not answering: try again next second
    if ok == fault:
        fault = not ok
        dm.alarm_set(tagctl, tagctl.TAG_ALM_SCAN_FAULT, fault)
    if not en:
        seen.clear()


def publish():
    global overflow, published_empty
    if not seen and published_empty:
        return       # nothing in range, and that is what the gateway has
    macs, rssis, over = tagsel.select(seen, ticks_ms(), dm.get(tagctl, tagctl.TAG_TIMEOUT),
                                      tagctl.TAG_MAX_TAGS)
    published_empty = not macs
    with dm.batch():
        dm.set(tagctl, tagctl.TAG_MAC, macs)
        dm.set(tagctl, tagctl.TAG_RSSI, rssis)
        if over != overflow:
            dm.alarm_set(tagctl, tagctl.TAG_ALM_OVERFLOW, over)
    overflow = over


def advertise():
    try:
        ble.advertise(NODE_ORG + sys.unique_id() + bytes(8), interval_ms=_ADVERTISE_MS)
    except OSError:
        pass   # the coprocessor is not answering; the core replays it once it does


async def run(tag_org=TAG_ORG):
    global pending, org
    org = tag_org
    ble.on_beacon(on_beacon)
    dm.on_written(tagctl, written)
    advertise()
    while True:
        pending = False
        apply_scan()
        publish()
        # A second, or sooner once a beacon window or a write sets pending.
        waited = 0
        while not pending and waited < _PERIOD_MS:
            await asyncio.sleep_ms(_POLL_MS)
            waited += _POLL_MS


def show(line):
    st = ble.stats()
    return "tags=%d scan=%s windows=%d dropped=%d" % (
        dm.get(tagctl, tagctl.TAG_COUNT), (applied_en, applied_ms), st["windows"], st["dropped"])
