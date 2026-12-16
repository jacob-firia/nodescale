<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Actuator (`actuator`)

A node application that drives one thing that moves or switches (a valve, a damper, a gate, a
linear actuator, a relay or contactor) to where the gateway wants it, and latches it off when
something goes wrong. Anyone who needs the gateway to command an output uses it instead of
writing a feature set, alarms and control logic of their own. It runs unchanged on Wi-SUN and
Thread.

The node owns motion and its safety: how long a move may take, the limit inputs, the latch.
The gateway owns intent: the setpoint, schedules, who may command, interlocks between nodes and
the acknowledgement of alarms. The node never times a move from the gateway, and never invents a
setpoint of its own.

This is the specification of what the application does. How an application is built in general
is [AppGuide.md](AppGuide.md); the calls it makes are in [the API reference](html/api/index.html).

## 1. The pieces

| Piece | Where | What it is |
|---|---|---|
| Pack | `packs/actuator/pack.yaml` | The application and an agent topic. No gateway code and no console pages: the gateway learns the set from the bundle |
| Application | `packs/actuator/apps/actuator/` | `main.py` (the wiring, the data model, the control loop), `motion.py` (position, moves, the latch), `drives.py` (the three wirings), `intent.py` (what it follows, which writes it takes), `app.json` |
| *Feature set* | `packs/actuator/apps/actuator/sets/actuator.json` | `actuator`, key 32, declared in the application ([AppGuide.md 3.6](AppGuide.md#36-how-an-applications-feature-sets-reach-a-node)) |
| Display hints | `packs/actuator/apps/actuator/spec.json` | Labels, units, ranges, enum labels, the alarm block and the settings to commission ([AppGuide.md 6.1](AppGuide.md#61-display-hints-specjson)) |
| Host tests | `firmware/python/tests/test_actuator.py` | `motion.py`, `drives.py` and `intent.py` against a model of the actuator, under pytest |
| Tests on the fakes | `firmware/python/sdk/tests/test_actuator_on_fakes.py` | `main.py` itself on the SDK's fakes of the node: gateway writes, refusals, the latch, a lost gateway |
| Agent topic | `packs/actuator/agent/actuator.md` | The set, its commands and its alarms in words, for an AI assistant on the gateway |

## 2. Wiring

`wiring` says how the actuator is wired. Two lines, `LINE_A` and `LINE_B` in `main.py`, do it:

| `wiring` | `LINE_A` | `LINE_B` | What it can do |
|---|---|---|---|
| 0, none | released | released | Nothing moves: the node as it starts, before it is commissioned |
| 1, spring return | the coil, energised to open | released | On/off only. Energised it goes to 100 % and is held there; off, its spring returns it to 0 % |
| 2, open and close lines | the open line | the close line | On/off and positioner. One relay or switch each way |
| 3, H-bridge | the enable | the direction, a plain output | On/off and positioner |

Every line that energises the actuator is a safe output ([AppGuide.md 1.9](AppGuide.md#19-outputs-the-core-keeps-safe-and-what-it-times)),
held off by the core whenever the application is not driving it: at boot, at a soft restart, when
the VM hangs, before every reset the core makes. The control loop drives it on a 1.5 s lease and
renews the lease every tick (100 ms), so a VM that stalls lets it go within 1.5 s rather than the
supervisor's 30 s. A reboot the core makes waits 500 ms with every output off for the actuator
to stop (`safe.settle_ms`). Only the H-bridge's direction line is a plain pin: it moves nothing
while the enable is off, and it changes only while the enable is off.

A drive never energises both directions, and after any change of direction keeps every line off
for 200 ms before energising again, so a relay pair never shorts a motor and an H-bridge never
reverses under load. A drive set up anew (at start, or after a change of wiring) waits the same
200 ms, counted from its first tick, before it energises anything, a spring-return drive included. `invert` swaps the two directions, for an actuator wired the
other way round.

`limits` says whether limit inputs are wired, `LIMIT_MIN` at the closed end and `LIMIT_MAX` at the
open end: none, switches that close to ground (the inputs pulled up), or active-high signals (the
inputs pulled down). A limit input takes a new state only once it has read the same for two
ticks (200 ms), so contact bounce or a glitch does not count. A change to `wiring`, `invert` or
`limits` releases the old lines (a safe output's declaration dropped, a plain pin set back to an
input) and sets up the new ones at once. A change to `wiring` or `invert` also stops any move and
forgets the position, since the old estimate no longer says which way is open.

## 3. Position and moves

Position is 0 to 100 %, 0 % the closed (retracted, off) end. With no position feedback it is
estimated from how long the drive ran, at 100 % per stroke, counted from the last end it reached.
`pos_src` says what `pos` rests on:

| `pos_src` | `pos` is |
|---|---|
| 0, unknown | NaN: no end reached since the node started |
| 1, limit input | exact: at an end, its limit input made |
| 2, run time | an estimate from run time since an end |

The stroke the estimate uses is `travel_s`, or the stroke the last calibration timed
(`travel_meas_s`) once there is one. A change to `wiring`, `limits` or `travel_s` forgets the
timed stroke, which belonged to the setup it was timed on.

Each tick (100 ms) turns the target into a goal: stay, an end, or a position between the ends. A
goal that differs from the last starts a move:

- **To an end**, with limit inputs: drive until that end's input makes. Without them: drive for
  the time the estimate says is left, plus a tenth of a stroke so the actuator seats against its
  stop, or a whole stroke and a tenth from an unknown position; it is then at the end, from run time.
- **To a position between the ends** (a positioner): drive toward it, and stop where the estimate
  reaches it. A move starts only when the position is more than `deadband` from the target, and
  once arrived it stays until the target changes: the estimate moves only while the drive runs,
  so restarting from its own overshoot would hunt back and forth. From an unknown position it
  first runs to the closed end, to have an end to count from.
- **Stay**: stop where it is. A spring-return actuator cannot stay part way, so for it stay is
  off, closed.

A move that drives for longer than `move_limit_s` without arriving trips the latch (5). A
spring-return actuator held open is not moving, so no timeout runs while it is held. `move_count`
counts the moves that arrived.

`activity` is stopped, opening, closing or calibrating. A calibration (`calibrate`) forgets the
position and runs to the closed end; with limit inputs it then runs to the open end and times the
stroke into `travel_meas_s`. It runs only while nothing is latched.

## 4. What it follows

The target is `setpoint`, unless a rule puts something in its place; `override` says which:

| `override` | The target |
|---|---|
| 0, setpoint | `setpoint`. In the on/off profile, 50 % or more is open |
| 1, start-up rule | `boot_do` from the node's start until the gateway is in touch again (it has the node's registration, or it writes anything): stay (the default), go to 0 %, go to 100 %. `boot_do` 3 follows `setpoint` from the start. It covers a node that starts with no gateway to follow; once the gateway is back, the `setpoint` the node kept is the gateway's again. A soft restart of the application (a crash, the heap guard) is not a start: it carries on following `setpoint` |
| 2, lost-gateway rule | `silence_do` while the gateway has been unheard for longer than `silence_s` (0, the default, never): keep the setpoint (the default), go to 0 %, go to 100 %. The setpoint again once the gateway is heard |

"Unheard" is both of the gateway's paths silent, its advertisements and its requests
(`nodescale.net.contact()`, [AppGuide.md 2.7](AppGuide.md#27-the-network)), since an
advertisement alone is often lost for minutes deep in a mesh.

With a gateway on the network, the start-up rule lasts only the seconds until the node is heard
again. The node then follows the `setpoint` it kept, which is the last one it took. If the
gateway's setpoint changed while the node was off the network, the actuator can start briefly
toward that old value. It turns round at the gateway's next poll, which re-sends the setpoint the
node does not yet report. Where even a brief move matters (a valve a person may be working on,
say), have the gateway write the setpoint it wants as soon as it hears the node again.

The commands are `rw` properties the gateway sends once; the application resets each in the same
batch it reads it in ([AppGuide.md 3.3](AppGuide.md#33-what-an-application-may-write)), clear
first, then stop, then calibrate:

| Command | What it does |
|---|---|
| `stop` | Stop now and latch off (fault 3) |
| `fault_clear` | Clear the latch. It follows its target again, so it may move at once |
| `calibrate` | Run end to end once (3) |

A command the core took while no application ran (between a crash and the restart, say) is
looked at once, at the application's start: a `stop` latches it off, while a `calibrate` or a
`fault_clear` is dropped, since nobody is watching for a stroke or a release just then.

The node takes a gateway write only when it can act on it (`dm.validate()`,
[AppGuide.md 3.4](AppGuide.md#34-gateway-writes)). A refused write keeps the old value, stays
pending on the gateway, and is reported in `app.wrRefused` with its code:

| Code | Refused |
|---|---|
| 1 | a `setpoint` while it is latched off. Asked again once `fault_clear` clears the latch |
| 2 | a `setpoint` outside 0 to 100 |
| 3 | the positioner profile on a spring-return drive |
| 4 | a `move_limit_s` no longer than `travel_s` and a tenth: a move to an end with no limit input runs that long |
| 5 | a `profile`, `wiring`, `limits`, `travel_s` or `deadband` outside what the application takes |

`profile`, `wiring`, `limits`, `travel_s`, `move_limit_s` and `deadband` are checked together, as one
group, so a write that changes one is checked against the rest.

## 5. Faults, the latch and alarms

A fault stops the drive and latches it off until `fault_clear`, whatever the target. `latch_cause` says
which, and its alarm is active while the latch holds:

| `latch_cause` | Alarm bit | When |
|---|---|---|
| 1, move did not arrive | 0, critical | A move drove for longer than `move_limit_s` |
| 2, both limit inputs made | 1, critical | Both limit inputs read made at once. It trips again while they do |
| 3, stopped by command | 3, info | `stop` |

Bit 2, Gateway lost (warning), is active while the lost-gateway rule applies; it latches nothing.

The latch survives a soft restart of the application, as the *feature set*'s values do
([AppGuide.md 2.6](AppGuide.md#26-soft-restart-and-reboot)), and a reboot or a power loss too: its
cause is kept in the application's `nodescale.nv` record 0 ([AppGuide.md 4.3](AppGuide.md#43-nodescalenv))
while it holds, and deleted when `fault_clear` clears it. A store that refuses the write is tried
again a minute later. Only `fault_clear` lets a latched actuator move again.

## 6. The `actuator` *feature set*

Key 32, declared in `sets/actuator.json`.

| Key | Property | Type | Access | Meaning |
|---|---|---|---|---|
| 1 | `setpoint` | float | rw_nv | Where the gateway wants it, % |
| 2 | `stop` | bool | rw | Stop and latch off |
| 3 | `fault_clear` | bool | rw | Clear the latch |
| 4 | `calibrate` | bool | rw | Run end to end once |
| 5 | `pos` | float | read | Position, %; NaN while unknown. Reported past a 1 % deadband |
| 6 | `pos_src` | uint8 | read | What `pos` rests on (3) |
| 7 | `activity` | uint8 | read | Stopped, opening, closing, calibrating |
| 8, 9 | `at_min`, `at_max` | bool | read | The limit inputs; false where none are wired |
| 10 | `latch_cause` | uint8 | read | Why it is latched off (5) |
| 11 | `latched` | bool | read | A fault holds the drive off |
| 12 | `travel_meas_s` | float | read | The stroke the last calibration timed, s; NaN before one |
| 13 | `move_count` | uint32 | read | Moves that arrived, since the node started |
| 14 | `override` | uint8 | read | What it follows (4) |
| 15 | `profile` | uint8 | rw_nv | On/off (0) or positioner (1); commission |
| 16 | `wiring` | uint8 | rw_nv | How it is wired (2); commission |
| 17 | `limits` | uint8 | rw_nv | The limit inputs (2); commission |
| 18 | `travel_s` | float | rw_nv | The full stroke, s; commission |
| 19 | `move_limit_s` | uint16 | rw_nv | A move driving longer trips the latch, s |
| 20 | `deadband` | float | rw_nv | A positioner this close to its target does not move, % |
| 21 | `silence_s` | uint16 | rw_nv | The gateway unheard this long applies `silence_do`, s; 0 never |
| 22 | `silence_do` | uint8 | rw_nv | Keep the setpoint, go to 0 %, go to 100 % |
| 23 | `boot_do` | uint8 | rw_nv | Stay, go to 0 %, go to 100 %, follow the setpoint |
| 24 | `invert` | bool | rw_nv | Swap the drive's directions |
| 25 to 28 | `alarm`, `alarms_active`, `alarms_rtn`, `alarms_ack` | | | The alarm quartet ([AppGuide.md 3.5](AppGuide.md#35-alarms)) |

The settings marked commission must be written before the node is in service: the gateway lists
the ones a node lacks on its commissioning checklist.

### 6.1 What is open

- **Position feedback** (a potentiometer or a 4 to 20 mA position signal on an analog input), with
  `pos_src` 3. `LIMIT_MIN` and `LIMIT_MAX` leave the analog pin free for it.
- **Load current**, for a stall and an over-current trip.
- **More than one actuator a node**: the set is one actuator, and a second would be a second set
  of the same shape. A node holds four safe outputs, enough for two actuators on open and close
  lines.
- **The measured stroke across a reboot**: `travel_meas_s` is a `read` value, so a reboot loses it
  and the estimate falls back to `travel_s` until the next calibration.

### 6.2 How the *feature set* may change

Keys are permanent ([AppGuide.md 3.7](AppGuide.md#37-rules-for-changing-a-feature-set)): a new
reading or setting takes the next free key, and a fault or alarm bit is added at the next number,
never renumbered. The values each enum names are in `motion.py` and `intent.py`, and their labels
in `spec.json`: change them together.

## 7. Testing

```bash
python3 -m pytest firmware/python/tests/test_actuator.py                     # the logic
python3 -m pytest firmware/python/sdk/tests/test_actuator_on_fakes.py        # main.py on the fakes
python3 firmware/python/tools/bundle.py build actuator --apps packs/actuator/apps --out /tmp
```

On a board, install it as any application ([AppGuide.md 7.1](AppGuide.md#71-on-a-board-over-usb-for-development)),
then act as the gateway at the console: `dm actuator wiring 2`, `dm actuator limits 1`,
`dm actuator setpoint 100`, and `act` for its state. With nothing wired to the lines, `safe` at
the console shows them energised and released as it moves.

## 8. Hardware

What the node needs: two outputs that switch the actuator's drive (a relay or MOSFET each, or an
H-bridge's enable and direction inputs), wired so that an output left floating at reset is off
(a pull to the off level), and, for limit switches, two inputs. The application names the lines
by the `board` module's names: `LINE_A` is `MB1_PWM`, `LINE_B` `MB1_RST`, `LIMIT_MIN` `MB1_INT`
and `LIMIT_MAX` `MB1_CS`. A board that puts them elsewhere changes those four lines of `main.py`.

### On the reference implementation

On the WP2 node these are pins of its mikroBUS socket. A mikroBUS relay or H-bridge board fits
it when its control pins are these; one that uses others needs those four lines of `main.py`
changed to match.
