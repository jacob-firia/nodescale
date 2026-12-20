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
_RETRY_MS = const(30000)        # between tries of a listen the coprocessor refused

dm.register(blesns)
seen = {}
applied_en = False      # this task's listen is on at the coprocessor
fault = False
retry_at = 0
overflow = False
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
    # Listen while listen_en is set. A listen the coprocessor refuses or does
    # not answer (one too old to know the request answers with an error) is the
    # fault alarm, retried every _RETRY_MS. Off is never a fault: a stop is
    # sent only for a listen this task started, and its failure is ignored,
    # since the core stops the listen with the application anyway.
    global applied_en, retry_at
    en = dm.get(blesns, blesns.LISTEN_EN)
    if not en:
        if applied_en:
            try:
                ble.listen(None)
            except OSError:
                pass
        applied_en = False
        set_fault(False)
        seen.clear()
        return
    if applied_en and not fault:
        return
    if fault and ticks_diff(retry_at, ticks_ms()) > 0:
        return
    try:
        ble.listen((bthome.UUID,), window_ms=_WINDOW_MS, duty=_DUTY)
        applied_en = True
        set_fault(False)
    except OSError:
        retry_at = ticks_add(ticks_ms(), _RETRY_MS)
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
    out = ["sensors=%d listen=%s" % (dm.get(blesns, blesns.SENS_COUNT), applied_en)]
    for mac, e in seen.items():
        out.append("%012x T=%.2f RH=%.1f batt=%d V=%.3f rssi=%d n=%d" % (
            mac, e[blesensel.TEMP], e[blesensel.HUM], e[blesensel.BATT], e[blesensel.VOLT],
            e[blesensel.RSSI], e[blesensel.READINGS]))
    return "\n".join(out)
