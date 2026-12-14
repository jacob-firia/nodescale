---
name: pair-a-zigbee-device
summary: Open the Zigbee network for a new device, confirm it joined, and name it; or remove one.
kind: operation
---
<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Pair a Zigbee device

Every step that changes the network needs an operator. A person must be at the device: pairing
starts on the device itself (a button held, or a power cycle), as its maker's instructions say.

1. Check the network is up: `GET /api/v1/zigbee/network` reads `online: true`.
2. Open it: `POST /api/v1/zigbee/permit-join`. It stays open for 120 s (`endsAt`); tell the
   person to start pairing on the device now.
3. Read `GET /api/v1/zigbee/devices` every few seconds until a new `ieeeAddress` appears and its
   `interviewState` reads `SUCCESSFUL`. `supported: false` means Zigbee2MQTT has no definition
   for the model: it joined, but its reports may not be decoded.
4. Name it: `POST /api/v1/zigbee/devices/{ieee}/rename` with `{"name": "hall_motion"}`. The name
   is also its MQTT topic, so anything that listens for the device by name must follow a rename;
   it may not hold `/`, `+` or `#` (422), nor be another device's name (409).

When the interview did not finish, `POST /api/v1/zigbee/devices/{ieee}/interview` runs it again;
when a device joined but sends no reports, `POST .../reconfigure` sets up its reporting again.
Wake a sleeping device (press its button) just before either, or it will not answer.

## Remove a device

`POST /api/v1/zigbee/devices/{ieee}/remove` with `{"force": false}` asks the device to leave.
For a device that is dead or gone, `{"force": true}` drops it from Zigbee2MQTT without asking;
it stays joined to the network until it is reset, so say so to the person.
