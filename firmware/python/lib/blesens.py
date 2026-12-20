# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# blesens: the blesns set's BLE half (firmware/python/docs/EnvSensor.md 2.6).
# While the gateway has blesns.listen_en set, listens for BTHome v2 service
# data (UUID 0xFCD2) and reports the strongest sensors in range with their
# readings. The core does not run it: it stops with the application. An
# application lists "blesens.py", "blesensel.py" and "bthome.py" in app.json's
# "lib", imports blesens (which registers blesns) and runs blesens.run() as an
# asyncio task.
from micropython import const
import asyncio
from time import ticks_add, ticks_diff, ticks_ms
from nodescale import ble, dm
from nodescale_features import blesns
import blesensel
import bthome

_WINDOW_MS = const(1000)
_DUTY = const(25)               # percent of the radio's time; the rest stays the mesh's
_POLL_MS = const(250)           # how soon a window or a write is acted on
_PERIOD_MS = const(1000)        # and the pass without one
_RETRY_MS = const(30000)        # between tries of a listen that failed
_ACCEPT_MS = const(10000)       # how long a listen may go unaccepted before it has failed

dm.register(blesns)
seen = {}
held = False            # a listen this task sent may be held by the core: only a stop ends it
asked_at = None         # when the listen was sent or last seen accepted; None: send it
retry_at = ticks_ms()
# The set outlives a VM restart, and so do its alarms: start from them, so a
# condition that has gone clears its alarm.
_active = dm.get(blesns, blesns.ALARMS_ACTIVE)
fault = bool(_active & (1 << blesns.BLESNS_ALM_LISTEN_FAULT))
overflow = bool(_active & (1 << blesns.BLESNS_ALM_OVERFLOW))
published_empty = False   # the last publish reported no sensors
# Set by a listen window or a gateway write; run() polls it, as tags.py does.
pending = True


def on_service_data(reports):
    global pending
    blesensel.heard(seen, reports, ticks_ms(), dm.get(blesns, blesns.RSSI_THRESH))
    pending = True


def written(s):
    global pending
    pending = True   # listen_en, the timeout or the threshold may have changed


def set_fault(on):
    global fault
    if on != fault:
        fault = on
        dm.alarm_set(blesns, blesns.BLESNS_ALM_LISTEN_FAULT, on)


def apply_listen():
    # Listen while listen_en is set. The core answers a listen made while the
    # coprocessor link is down at once and sends it when the link is back, so
    # success is ble.listening(), not the call's return. A listen that raises,
    # or that the coprocessor has not accepted for _ACCEPT_MS (a coprocessor
    # too old to know the request refuses it), is the fault alarm, and is sent
    # again every _RETRY_MS. Off is never a fault: a stop is sent for any
    # listen this task sent, and its failure is ignored, since the core stops
    # the listen with the application anyway.
    global held, asked_at, retry_at
    now = ticks_ms()
    if not dm.get(blesns, blesns.LISTEN_EN):
        if held or ble.listening():
            try:
                ble.listen(None)
            except (OSError, ValueError):
                pass
        held = False
        asked_at = None
        set_fault(False)
        seen.clear()
        return
    if asked_at is not None:
        if ble.listening():
            asked_at = now
            set_fault(False)
        elif ticks_diff(now, asked_at) >= _ACCEPT_MS:
            asked_at = None
            retry_at = ticks_add(now, _RETRY_MS)
            set_fault(True)
        return
    if fault and ticks_diff(retry_at, now) > 0:
        return
    held = True
    try:
        ble.listen((bthome.UUID,), window_ms=_WINDOW_MS, duty=_DUTY)
        asked_at = now
    except (OSError, ValueError):
        retry_at = ticks_add(now, _RETRY_MS)
        set_fault(True)


def publish():
    global overflow, published_empty
    if not seen and published_empty:
        return       # nothing in range, and that is what the gateway has
    cols, over = blesensel.select(seen, ticks_ms(), dm.get(blesns, blesns.SENS_TIMEOUT),
                                  blesns.BLESNS_MAX_SENSORS, blesns.BLESNS_AGE_STEP_S)
    published_empty = not cols[0]
    with dm.batch():
        for key, values in zip((blesns.SENS_ADDR, blesns.SENS_TEMP, blesns.SENS_HUM,
                                blesns.SENS_BATT, blesns.SENS_VOLT, blesns.SENS_RSSI,
                                blesns.SENS_AGE), cols):
            dm.set(blesns, key, values)
        if over != overflow:
            dm.alarm_set(blesns, blesns.BLESNS_ALM_OVERFLOW, over)
    overflow = over


async def run():
    global pending
    ble.on_service_data(on_service_data)
    dm.on_written(blesns, written)
    while True:
        pending = False
        apply_listen()
        publish()
        # A second, or sooner once a window or a write sets pending.
        waited = 0
        while not pending and waited < _PERIOD_MS:
            await asyncio.sleep_ms(_POLL_MS)
            waited += _POLL_MS


def show(line):
    out = ["sensors=%d listening=%s" % (dm.get(blesns, blesns.SENS_COUNT), ble.listening())]
    for mac, e in seen.items():
        out.append("%012x T=%.2f RH=%.1f batt=%d V=%.3f rssi=%d n=%d" % (
            mac, e[blesensel.TEMP], e[blesensel.HUM], e[blesensel.BATT], e[blesensel.VOLT],
            e[blesensel.RSSI], e[blesensel.READINGS]))
    return "\n".join(out)
