---
name: alarms
summary: Reading a node's alarms, finding the cause behind them, and clearing returned-to-normal ones.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Alarms

## What an alarm is

- Each feature set with alarms has its own bit mask (`alarms_active`, and `alarms_rtn` for
  alarms that returned to normal). The bit numbers of two sets mean different things: decode
  each against its own set in the schema, and never combine two sets' masks.
- Report an alarm by its name from the schema, not by a page's wording.
- The alarm list (`GET /api/v1/alarms`) keeps cleared alarms. Filter on the active ones.
- A latched alarm can be old history on a node that has stopped acting. Check that the
  condition can still happen before calling it live.

## Finding the cause

- An alarm's name is not a diagnosis. Most alarms are consequences of something further
  upstream: power, the link to the gateway, a missing sensor.
- Give each faulted node one cause, the most upstream one, testing causes in order, and check
  that the groups add up to the total. Counting symptoms instead overstates the damage many
  times over.
- Some states raise no alarm at all (a node never put into service, for one). A census needs
  the property, not only the alarm list.
- A scan sees only what is live at that moment. An intermittent fault needs history
  (`GET /api/v1/nodes/{id}/alarm-history`); an alarm's `occurrenceCount` counts only since
  the gateway last restarted.

## Clearing

- An alarm can be acknowledged only once it has returned to normal (`returnedToNormal` on the
  snapshot's alarm). Acknowledging it (`POST /api/v1/alarms/{alarm_id}/acknowledge`, or every
  returned alarm on a node with `POST /api/v1/nodes/{id}/acknowledge-all`) archives it. An
  alarm still in effect is refused and stays active: fix the cause first.
- `POST /api/v1/nodes/{id}/clear-rtn` removes returned alarms that were acknowledged some
  other way and are still listed.
- The counts (`GET /api/v1/alarms/counts`) and the list can disagree for a moment while the
  node catches up. Read again after the node's next poll before repeating a clear.
