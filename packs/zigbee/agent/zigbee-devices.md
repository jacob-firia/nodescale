---
name: zigbee-devices
summary: What the gateway knows of its Zigbee devices, how to read them and the network, and what each answer means.
kind: guide
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Zigbee devices

A gateway whose 2.4 GHz radio runs Zigbee serves off-the-shelf Zigbee devices (sensors, switches,
keypads) through Zigbee2MQTT. Zigbee devices are not nodes: they have no twin, no feature sets
and no alarms, and they never appear under `/api/v1/nodes` or in the site snapshot. Read them
under `/api/v1/zigbee`.

## Reading

| Route | What it gives |
|---|---|
| `GET /api/v1/zigbee/devices` | Every paired device but the coordinator |
| `GET /api/v1/zigbee/devices/{ieee}` | One device, with its latest `state` message and its `exposes` |
| `GET /api/v1/zigbee/network` | Whether Zigbee2MQTT is online, its version, the channel, PAN ID and coordinator |

A device's `battery`, `linkQuality` and `lastSeen` come from its latest report since the gateway
started. A sleeping sensor reports only on an event or every few hours, so after a gateway
restart these read null until it next reports: that is not a fault. `availability` is set only
when Zigbee2MQTT's availability check is on; null means unknown, not offline.

`state` is the device's own message as Zigbee2MQTT published it, and `exposes` says what each of
its keys means (a binary `occupancy`, a numeric `temperature` with its unit). Read `exposes`
before saying what a value means: the keys differ from model to model. A key `exposes` names that
is missing from `state` may be a secret the gateway never serves: a lock's PINs (`pin_code`), a
code typed on a keypad (`action_code`), anything named a key, password, secret or token. Say it is
not shown; never ask the person for it.

`linkQuality` runs 0 to 255, higher is better. A device with a low figure whose reports go
missing is usually helped by a mains-powered Zigbee router between it and the gateway.

## Answers that are not data

- **503**: Zigbee2MQTT cannot be reached. The radio does not run Zigbee, the Zigbee services are
  not installed, or they are starting. Read `GET /api/v1/gateway/meshes` to see what the 2.4 GHz
  radio runs before saying anything is broken.
- **504**: Zigbee2MQTT did not answer a request in time. Try once more; do not repeat it in a loop.
- **502**: Zigbee2MQTT refused the request; `detail` carries its own words.
- **422** on a rename: the name cannot be a topic (`detail` says why: no `/`, `+`, `#`, control
  characters or edge spaces, and not `bridge`). **409**: another device has that name.

The network key is never served, by any route.
