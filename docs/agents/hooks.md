<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# What a node tells an agent

An agent never talks to a node. It reads the site through the gateway: the facts API
(`/api/v1/facts/*`) and the agent tools built on it ([tools.md](tools.md)). Everything it learns
about a node, the node first promised to the gateway. This page lists the six promises a node
makes, what an application author does to keep each one, and where an agent sees it.

Keep these promises and an agent can read, check and change your node with no code written for
it. A fact that reaches the gateway only as console text, or only in your head, does not reach an
agent.

## 1. Its properties describe themselves

Each property of a *feature set* carries a label and a unit, and may carry a range, enum names
and bit names, as data the gateway reads, never only in description text.

- **You write:** the set's spec. For a set the application declares, `spec.json` in the bundle;
  for a compiled set, its fragment's spec (`shared/spec/sets/`). Keys: `label`, `help`, `unit`,
  `decimals`, `min`, `max`, `enum` (`{"0": "Off"}`), `kind`, `writable`, `commission`, and `bits`
  (each with `label` and `severity`). The format is `shared/spec/spec_v1.py`.
- **The gateway:** learns an application's spec when its bundle is uploaded, and refuses a write
  outside `min`..`max` naming the range.
- **An agent sees:** each value's label and unit in `nodes`, read from `/api/v1/facts/snapshot`,
  and in each node's checklist the `commission` settings it still needs before it is in service.
  The facts API does not yet serve ranges, enum names or bit names; the console's property page
  does (`/api/v1/nodes/{id}/advanced/schema`).

## 2. A write has an outcome

A setting the node takes is reported back; a command acts and clears; a value outside the
setting's range never reaches the node.

- **You write:** a `min` and `max` in the spec for each setting, so the gateway can refuse a bad
  value, and an idempotent `dm.on_written(set, callback)`: the core commits each write before
  calling it, and the gateway resends a value until the node reports it back, so the callback
  runs again for values it already has (AppGuide 3.4).
- **The gateway:** refuses a value outside the range, naming it, before sending; resends a
  persistent (`rw_nv`) value every poll until the node reports it; and tracks each write as
  pending, synced, stuck, offline or failed. A command (`rw`) is sent once and not echoed.
- **An agent sees:** `set` lists what it did not do first; `landed` reports each node and
  property as landed, pending, stuck, offline or failed. Accepted is not landed.

## 3. Its alarms have names and severities

Each alarm bit has a name and a tier (critical, warning or info), so an agent can say what is
wrong and how much it matters without decoding bits.

- **You write:** for a set the application declares, the `alarms` block of `spec.json` (`state`,
  `active`, `rtn`, `ack`, and `bits` with each bit's `label` and `severity`); the node raises a
  bit with `dm.alarm_set`. A compiled set names its alarms in the gateway's alarm catalog
  instead, where the alarm's type sets its tier.
- **The gateway:** turns a learned set's bits into alarms of type `app_alarm`, each at the tier
  its spec gave it, on the alarm list and in the facts snapshot alike.
- **An agent sees:** `alarms`, most severe first, and each node's active alarms in `nodes`.

## 4. It keeps a health record

What is running, whether it is healthy and what last went wrong are properties, not log lines.

- **The core keeps:** in `node`, `featSets`, `featureMask`, the update state (`fwMainSta`,
  `fwCoprocSta`, `fwMainErr`, `fwMainPct`) and `logSeq`; in the `app` set, `cur`, `set`, `sta`,
  `err`, `pct`, `hash`, `fault`, `crashCnt` and `exc`. The node log keeps warnings and above from
  `nodescale.sys.log`.
- **You write:** a sensor's own health as a property, as the reference application does with
  `envsns.sensor_ok`, set in the same `dm.batch()` as the reading.
- **An agent sees:** these properties in `nodes` (state values as numbers), and versions through
  the `firmware-updates` guide topic. The node log is on the console's node page
  (`/api/v1/nodes/{id}/log`), not yet in the facts API.

## 5. Its console reads, and it acts through properties

The node console is for reading. Anything the gateway or an agent changes, it changes by writing
a property.

- **The rule:** a dev build answers every console command over the mesh's `cmd`. A secure build
  answers only status reads there: `dm`, one property's `dm <set> <prop>`, `app` and `log`. Every
  other line, a write, `py`, and every command an application registers with
  `nodescale.cli.register`, gets `refused: USB only in a secure build`. USB is never filtered. The
  table is `shared/mesh_commands.py`.
- **So you write:** mesh-visible application state as data-model properties, never only as a
  console command's output.
- **An agent sees:** no console tool. The `mesh-health` guide topic tells it what the console
  answers and to prefer properties.

## 6. It runs without hardware

A node's behaviour can be exercised with no board, so an agent's work can be tried before it
touches a site.

- **You write:** a simulated driver beside the real one, swapped in when bundling
  (`--substitute sht4x.py=sht4x_sim.py`, AppGuide 8.3), and logic in plain modules that test on
  the host.
- **The gateway:** runs a mock mesh whose nodes behave like the real ones: the reference
  application's environment sensor drifts its readings, applies alarm hysteresis and refuses
  bad writes.
- **An agent sees:** the same tools against the mock as against a site; the agent core's
  integration tests run against the mock fleet. An application's own tests run on the host
  against the SDK's fakes of `nodescale`, `machine` and `board` (`nodescale app test`).
