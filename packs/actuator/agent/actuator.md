---
name: actuator
summary: What an actuator node reports in its actuator set, how to command it safely, and what its faults, latch and alarms mean.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The actuator

A node running the `actuator` application drives one valve, damper, gate, linear actuator or
switched load, and reports it in the feature set `actuator`. Position is 0 to 100 %, and 0 % is
the closed (retracted, off) end. The schema (`GET /api/v1/nodes/{id}/advanced/schema`) gives every
property's label, unit, range and enum labels; this topic says what they mean.

## Commanding it

- **Move it** by writing `setpoint`, 0 to 100. A node in the on/off profile takes 50 or more as
  open. It is a persistent setting: the gateway re-sends it every poll until the node reports
  it, so read `setpoint`'s sync state to confirm the node took it, and `pos` and `activity` to
  watch the move.
- **Stop it** by writing `stop` true. It stops at once and latches off. The node clears the
  command itself once it has acted on it.
- **Release it** by writing `fault_clear` true, once whatever stopped it is dealt with. It then
  follows `setpoint` again, so check `setpoint` first: it may start moving at once.
- **Calibrate it** by writing `calibrate` true. It runs to the closed end, and with limit inputs
  on to the open end, timing the stroke into `travel_meas_s`. Only do this when the person
  agrees: it moves the actuator through its whole travel.

Moving a real valve or gate has consequences outside the network. Confirm with the person before
writing `setpoint`, `calibrate` or `fault_clear`, and say what will move.

## What it reports

| Property | Meaning |
|---|---|
| `pos` | Position now, %. Unknown (NaN) until it has reached an end since it started |
| `pos_src` | What `pos` rests on: unknown, a limit input (exact, at an end), run time (an estimate) |
| `activity` | Stopped, opening, closing or calibrating |
| `at_min`, `at_max` | The closed-end and open-end limit inputs, where wired |
| `latched`, `latch_cause` | Whether a fault holds the drive off, and which one |
| `override` | Following the setpoint, the start-up rule, or the lost-gateway rule |
| `move_count` | Moves completed since the node started |

## Faults and alarms

A fault stops the drive and latches it off until `fault_clear`. While it is latched, a new
`setpoint` is refused by the node and stays pending; the node's `app.wrRefused` says so.

| Alarm bit | Fault | What it means, and what to do |
|---|---|---|
| 0, Move did not arrive (critical) | did not arrive | A move drove longer than `move_limit_s` without reaching its end or limit: jammed, unpowered, or a limit input not wired. Someone should look before it is cleared |
| 1, Both limit inputs made (critical) | both limits | The two limit inputs read made at once: wiring or a switch has failed. It stays latched while they do |
| 2, Gateway lost (warning) | none | The node heard no gateway for longer than `silence_s` and applied `silence_do`. Returns to normal once the gateway is heard again |
| 3, Stopped by command (info) | stopped | Someone wrote `stop`. Clears with `fault_clear` |

## Its settings

The settings marked for commissioning (`wiring`, `profile`, `limits`, `travel_s`) say how the
actuator is wired and must be set before it is in service; the commissioning checklist lists the
ones a node lacks. The node refuses a combination that cannot work, as a whole: a positioner on
a spring-return drive, or a `move_limit_s` no longer than `travel_s` and a tenth.
