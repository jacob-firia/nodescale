# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# actuator: drives one valve, damper, gate, linear actuator or switched load to where
# the gateway wants it, and latches it off on a fault (firmware/python/docs/Actuator.md).
#
# main.py only wires things together. Where the actuator is and which way to drive it is
# motion.py, how each wiring drives its lines is drives.py, and what it follows is
# intent.py: plain modules the host tests run.
import asyncio
import board
import errno
import machine
import time

import drives
import intent as it
import motion as m
from nodescale import cli, dm, net, nv, safe, sys
from nodescale_features import actuator as A

# The wiring, on the node's expansion header. LINE_A and LINE_B energise the actuator, so
# each is a safe output whenever it does; a direction line is a plain pin.
LINE_A = board.MB1_PWM      # spring return: the coil; pair: the open line; H-bridge: the enable
LINE_B = board.MB1_RST      # pair: the close line; H-bridge: the direction
LIMIT_MIN = board.MB1_INT   # the closed-end limit input
LIMIT_MAX = board.MB1_CS    # the open-end limit input

TICK_MS = 100
#: A limit input changes state only after reading the same this many ticks in a row.
DEBOUNCE_TICKS = 2
#: The nodescale.nv record that keeps the latch through a reboot: the latch's cause, or none.
LATCH_KEY = 0
#: A latch record the store refused is written again no sooner than this.
RETRY_MS = 60000
#: A reboot the core makes waits this long, every output off, for the actuator to stop.
SETTLE_MS = 500

mot = m.Motion()
drive = drives.Drive()
limit_pins = [None, None]
limit_made = [False, False]
limit_odd = [0, 0]          # ticks in a row a limit input has read other than its state
latch_saved = [0, 0]        # the cause in the store (0 none), and when a write was last tried
contact = [0, 0]
cfg = [0.0, 0, 0, 0, 0]     # setpoint, silence_s, silence_do, wiring, limits
alarms_now = [0]
built = [-1, None, -1]      # the drive, invert and limit inputs the lines are set up for
NAN = float("nan")
pending = [True]            # a gateway write to act on, at the next tick


def check_setpoint(candidate, current):
    return it.check_setpoint(candidate[A.SETPOINT], mot.latched)


def check_config(candidate, current):
    return it.check_config(candidate[A.PROFILE], candidate[A.WIRING], candidate[A.LIMITS],
                           candidate[A.TRAVEL_S], candidate[A.MOVE_LIMIT_S], candidate[A.DEADBAND])


def guard_setpoint():
    """(Re)validate the setpoint group: also forgets a refusal, once the latch has cleared."""
    dm.validate(A, check_setpoint, (A.SETPOINT,))


def _forget(pin):
    try:
        safe.forget(pin)
    except (OSError, ValueError):
        pass                # nothing declared on it


def build_drive(kind, invert):
    """The drive for ``kind``, its lines declared; every line it does not use released."""
    global drive
    drive.safe()
    if isinstance(drive, drives.HBridge):
        drive.dir_line.init(machine.Pin.IN)     # released: no longer driven either way
    if kind == m.DRIVE_SINGLE:
        _forget(LINE_B)
        drive = drives.Single(safe.Output(LINE_A, safe=0))
    elif kind == m.DRIVE_PAIR:
        drive = drives.Pair(safe.Output(LINE_A, safe=0), safe.Output(LINE_B, safe=0), invert)
    elif kind == m.DRIVE_HBRIDGE:
        _forget(LINE_B)
        drive = drives.HBridge(safe.Output(LINE_A, safe=0), machine.Pin(LINE_B, machine.Pin.OUT, value=0),
                               invert)
    else:
        _forget(LINE_A)
        _forget(LINE_B)
        drive = drives.Drive()


def build_limits(kind):
    limit_made[0] = limit_made[1] = False
    limit_odd[0] = limit_odd[1] = 0
    if kind == 0:
        for pin in limit_pins:
            if pin is not None:
                pin.init(machine.Pin.IN, None)
        limit_pins[0] = limit_pins[1] = None
        return
    pull = machine.Pin.PULL_UP if kind == 1 else machine.Pin.PULL_DOWN
    limit_pins[0] = machine.Pin(LIMIT_MIN, machine.Pin.IN, pull)
    limit_pins[1] = machine.Pin(LIMIT_MAX, machine.Pin.IN, pull)


def read_limits():
    """Sample both limit inputs, each taking a new state only once it has held DEBOUNCE_TICKS."""
    level = 0 if cfg[4] == 1 else 1
    for i in range(2):
        pin = limit_pins[i]
        if pin is None:
            continue
        if (pin.value() == level) == limit_made[i]:
            limit_odd[i] = 0
            continue
        limit_odd[i] += 1
        if limit_odd[i] >= DEBOUNCE_TICKS:
            limit_made[i] = not limit_made[i]
            limit_odd[i] = 0


def save_latch(now):
    """Keep the latch's cause in the store, so a reboot finds it latched; retried if refused."""
    cause = mot.fault if mot.latched else 0
    if cause == latch_saved[0] or latch_saved[1] and time.ticks_diff(now, latch_saved[1]) < RETRY_MS:
        return
    latch_saved[1] = now or 1
    try:
        if cause:
            nv.put(LATCH_KEY, bytes((cause,)))
        else:
            nv.delete(LATCH_KEY)
    except OSError as e:
        if e.args[0] != errno.EIO:
            raise
        return                  # the store refused it: kept in RAM, tried again later
    latch_saved[0] = cause
    latch_saved[1] = 0


def configure():
    """Read the gateway's settings, and rebuild what a change of wiring needs."""
    kind = dm.get(A, A.WIRING)
    limits = dm.get(A, A.LIMITS)
    invert = dm.get(A, A.INVERT)
    if kind != built[0] or invert != built[1]:
        build_drive(kind, invert)
        built[0], built[1] = kind, invert
    if limits != built[2]:
        build_limits(limits)
        built[2] = limits
    cfg[0] = dm.get(A, A.SETPOINT)
    cfg[1] = dm.get(A, A.SILENCE_S)
    cfg[2] = dm.get(A, A.SILENCE_DO)
    cfg[3] = kind
    cfg[4] = limits
    mot.configure(dm.get(A, A.PROFILE), kind, limits != 0, int(dm.get(A, A.TRAVEL_S) * 1000),
                  dm.get(A, A.MOVE_LIMIT_S) * 1000, dm.get(A, A.DEADBAND), invert)


def commands():
    """Act on the gateway's commands, each reset in the same batch it is read in."""
    with dm.batch():
        clear = dm.get(A, A.FAULT_CLEAR)
        stop = dm.get(A, A.STOP)
        cal = dm.get(A, A.CALIBRATE)
        if clear:
            dm.set(A, A.FAULT_CLEAR, False)
        if stop:
            dm.set(A, A.STOP, False)
        if cal:
            dm.set(A, A.CALIBRATE, False)
    if clear and mot.latched:
        mot.clear()
        guard_setpoint()
    if stop:
        mot.trip(m.FAULT_STOPPED)
    if cal:
        mot.calibrate()


def written(s):
    pending[0] = True
    aim.heard()


def publish(lost):
    want = mot.alarms() | ((1 << m.ALM_LOST_GATEWAY) if lost else 0)
    with dm.batch():
        dm.set(A, A.POS, mot.pos)
        dm.set(A, A.POS_SRC, mot.src)
        dm.set(A, A.ACTIVITY, mot.motion)
        dm.set(A, A.AT_MIN, limit_made[0])
        dm.set(A, A.AT_MAX, limit_made[1])
        dm.set(A, A.LATCH_CAUSE, mot.fault)
        dm.set(A, A.LATCHED, mot.latched)
        dm.set(A, A.MOVE_COUNT, mot.moves)
        dm.set(A, A.OVERRIDE, aim.override)
        dm.set(A, A.TRAVEL_MEAS_S, mot.travel_meas_ms / 1000 if mot.travel_meas_ms else NAN)
        changed = want ^ alarms_now[0]
        if changed:
            for bit in range(m.ALM_STOPPED + 1):
                if changed & (1 << bit):
                    dm.alarm_set(A, bit, bool(want & (1 << bit)))
            alarms_now[0] = want


async def control():
    last = time.ticks_ms()
    ran = 0
    while True:
        await asyncio.sleep_ms(TICK_MS)
        now = time.ticks_ms()
        dt = time.ticks_diff(now, last)
        last = now
        if pending[0]:
            pending[0] = False
            configure()
            commands()
        net.contact(contact)
        silent = contact[0] if contact[0] < contact[1] else contact[1]
        lost = it.lost(silent, cfg[1])
        if aim.boot and net.registered():
            aim.heard()
        target = aim.target(cfg[0], cfg[2], lost)
        read_limits()
        out = mot.step(dt, ran, target, limit_made[0], limit_made[1])
        ran = drive.apply(out, dt)
        publish(lost)
        save_latch(now)


def status(line):
    return "pos=%s src=%d activity=%d latch_cause=%d latched=%s move_count=%d override=%d out=%d" % (
        mot.pos, mot.src, mot.motion, mot.fault, mot.latched, mot.moves, aim.override, mot.out)


with dm.batch():
    started = dm.register(A)
    guard_setpoint()
    dm.validate(A, check_config, (A.PROFILE, A.WIRING, A.LIMITS, A.TRAVEL_S, A.MOVE_LIMIT_S, A.DEADBAND))
    # A command the core took while no application ran: a stop is acted on below, while a
    # calibrate or a fault clear is dropped, since nobody is watching for it to run now.
    stopped = dm.get(A, A.STOP)
    dm.set(A, A.STOP, False)
    dm.set(A, A.FAULT_CLEAR, False)
    dm.set(A, A.CALIBRATE, False)
    dm.set(A, A.ACTIVITY, m.STOPPED)

safe.settle_ms(SETTLE_MS)
configure()

if started == "same":
    # A soft restart: the set kept its values, and every output went off meanwhile. The
    # latch holds; the position is now an estimate at best.
    if dm.get(A, A.LATCHED):
        mot.trip(dm.get(A, A.LATCH_CAUSE))
    mot.moves = dm.get(A, A.MOVE_COUNT)
    alarms_now[0] = dm.get(A, A.ALARMS_ACTIVE)
    meas = dm.get(A, A.TRAVEL_MEAS_S)
    if meas == meas:
        mot.travel_meas_ms = int(meas * 1000)
    pos = dm.get(A, A.POS)
    if pos == pos and dm.get(A, A.POS_SRC) != m.SRC_NONE:
        mot.pos, mot.src = pos, m.SRC_TIMED

kept = nv.get(LATCH_KEY)
if kept:
    latch_saved[0] = kept[0]
    if not mot.latched:
        mot.trip(kept[0])           # latched before a reboot: still latched
if stopped and not mot.latched:
    mot.trip(m.FAULT_STOPPED)       # a latch already held keeps its own cause

# The start-up rule is for a node that starts; a soft restart (a crash, the heap guard)
# carries on following the setpoint.
aim = it.Intent(it.BOOT_FOLLOW if started == "same" else dm.get(A, A.BOOT_DO))
dm.on_written(A, written)
cli.register("act", status, "actuator: position, activity, latch and its cause")
sys.ready()
asyncio.run(control())
