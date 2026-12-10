<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The AltBeacon format

The BLE advertisement asset tags send and nodes scan for, and the beacon a node sends itself.
A node scans and advertises under its application's control (`nodescale.ble`, `TheoryOfOps.md`
7.3); on a node with a coprocessor the coprocessor runs BLE (`wp2_mg24_app/svc_ble.c`).
What a node reports from a scan is the `tagctl` feature set (`shared/features_core.py`).

## Wire format

One manufacturer-specific AD structure, 28 bytes, in a non-connectable advertisement:

| Offset | Size | Field | Value |
|---:|---:|---|---|
| 0 | 1 | AD length | `0x1B` |
| 1 | 1 | AD type | `0xFF` (manufacturer specific) |
| 2-3 | 2 | Manufacturer ID | `0x005A` (Radius Networks), little-endian |
| 4-5 | 2 | Beacon code | `0xBEAC`, big-endian: the AltBeacon discriminator |
| 6-25 | 20 | Beacon ID | below |
| 26 | 1 | Reference RSSI | signed, dBm at 1 m |
| 27 | 1 | Manufacturer reserved | 0 |

A scanner walks every AD structure in an advertisement and takes the first that matches, so other
structures may precede it (a node's beacon starts with a flags AD, `0x02 0x01 0x04`).

### The beacon ID

| Bytes of the ID | Size | Field |
|---:|---:|---|
| 0-3 | 4 | ORG_ID: who sent it, the only field a scanner filters on |
| 4-19 | 16 | Data: defined per ORG_ID |

| ORG_ID | Sent by | Data |
|---|---|---|
| `4E 53 41 54`, ASCII `NSAT` | asset tags: the project's tag org ID | 16 zero bytes |
| `46 57 50 32`, ASCII `FWP2` | a node running `envsensor` | the node's device id, its EUI-64 (8 bytes, `nodescale.sys.unique_id()`), then 8 zero bytes |

A distinct ORG_ID is what keeps a tag scanner from taking a node for a tag. `NSAT` is `TAG_ORG` in
`firmware/python/lib/tags.py`, the one place it is set; `FWP2` is `NODE_ORG` there.

## Scanning

| | The core (`nodescale.ble`; `svc_ble.c` on the reference node) |
|---|---|
| Match | AD type and beacon code; the manufacturer ID only if the application names one; the ID's first bytes against the application's prefix (up to 20) |
| Reported to the main SoC | once per window (`window_ms`), each beacon ID heard: count, last and strongest RSSI, reference RSSI, reserved byte, manufacturer ID, address; at most 24 IDs a window, the rest counted as overflow |
| Who sets it | the application (`nodescale.ble.scan`); the radio scans a `duty` share of each 100 ms, the rest left to Thread |

`envsensor` scans for prefix `TAG_ORG` (`NSAT`) with any manufacturer ID, at 25 % duty
(`firmware/python/lib/tags.py`). An application whose tags carry another ORG_ID names it:
`tags.run(tag_org=b"...")`.

## The node's own beacon

`envsensor` advertises from the moment it starts, whether or not it is scanning: ORG_ID `FWP2`,
the node's EUI-64, manufacturer ID `0x005A`, reference RSSI -59, every 1000 ms at 0 dBm (the
defaults of `nodescale.ble.advertise`). A phone or another node can find the unit by it. It stops with
the application, since the core advertises nothing of its own. The port caps transmit power (at
10 dBm on the reference node, `SL_BT_CONFIG_MAX_TX_POWER`).

## Provisioning tags

Tags are provisioned with the AltBeacon profile tool, whose fields carry iBeacon names for the
same 20 bytes:

| Tool field | Beacon ID bytes | For an `NSAT` tag |
|---|---|---|
| Company code | (manufacturer ID) | `0x005A` |
| GUID | 0-15 | `4E 53 41 54` (`NSAT`), then 12 zero bytes |
| Major | 16-17 | `0x0000` |
| Minor | 18-19 | `0x0000` |

`TAG_ORG` and the tool's settings must agree: a node never hears a tag provisioned with any
other ORG_ID, so a tag provisioned with another product's ORG_ID is provisioned again before
the node can see it. `0x005A` is Radius Networks' company ID, which AltBeacon uses; an application
that scans for tags under another company ID names it (`nodescale.ble.scan`).
