<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The Zigbee pack

Zigbee on the gateway's 2.4 GHz radio, for off-the-shelf Zigbee devices: sensors, switches,
keypads. Zigbee is a radio protocol with **no platform mesh**: Zigbee devices are never nodes,
twins or CoAP peers, and never reach telemetry or a connector. They live in
[Zigbee2MQTT](https://github.com/Koenkk/zigbee2mqtt), which the pack reaches only through its MQTT
bridge API.

The reference application composes it: its gateway side in `src/composition/demo.py` in the
gateway server, its page in the reference console (`packs/demo/web/src/app/register-packs.ts`).
It costs nothing until a radio runs Zigbee: with no broker named, nothing listens and the routes
answer 503, and the console's rail shows no Zigbee entry. A product that does not want it leaves
`zigbee_registration()` and `zigbeeWebPack()` out of its lists of packs.

| Part | Where |
|---|---|
| Manifest | [`pack.yaml`](pack.yaml) |
| Gateway code | [`gateway/gateway-server/src/packs/zigbee/`](../../gateway/gateway-server/src/packs/zigbee/) |
| Console page | [`web/`](web/README.md), `@iot/zigbee-web` |
| Its tests | [`gateway/gateway-server/tests/unit/packs/zigbee/`](../../gateway/gateway-server/tests/unit/packs/zigbee/), against a fake Zigbee2MQTT, no network |
| Agent topics | [`agent/`](agent/) |
| Zigbee2MQTT and its broker on a gateway | [`deploy/zigbee/`](../../deploy/zigbee/compose.zigbee.yml), below |

## What it registers

`zigbee_registration(bridge=None, *, firmware_image=None)` returns one `PackRegistration`:

- **Radio protocol** `zigbee` on `2p4ghz`, labelled Zigbee, run by the `zigbee2mqtt` container,
  with no border router and no settings. So `PUT /api/v1/gateway/meshes/2p4ghz
  {"protocol": "zigbee"}` works with no settings: it writes `PROTOCOL=zigbee`, adds `CHANNEL=25`
  when the file names no channel, restarts the old protocol's container and `zigbee2mqtt`, and
  restarts the gateway. It owns no radio file keys, so a `CHANNEL` or `TX_POWER` set by hand or at
  setup is kept on every write: a rewritten channel would make every device rejoin.
  `firmware_image` names the coprocessor image the radio needs to run Zigbee, for a host that
  flashes its radios; leave it None for a coordinator the host does not flash.
- **Routes** under `/api/v1/zigbee` (below).
- **A startup step** `zigbee` that starts the bridge's listener and, at shutdown, closes its
  session.

## Settings

| Variable | Default | What it is |
|---|---|---|
| `ZIGBEE_MQTT_URL` | none | The broker Zigbee2MQTT publishes on, `mqtt://[user[:password]@]host[:port]`. Unset, nothing listens and every route answers 503 |
| `ZIGBEE_BASE_TOPIC` | `zigbee2mqtt` | Zigbee2MQTT's base topic, as its configuration sets it |

## The session listens from the start

Zigbee2MQTT publishes a device's state only when the device reports, retains none of it (retained,
a motion report or a button press would replay at every start), and answers no request for its
cached state. So the bridge listens for as long as the gateway runs. At startup it connects to
`ZIGBEE_MQTT_URL`, subscribes to `<base>/#`, and reconnects every 30 s while the broker is down; a
request with no session open connects at once. The bridge keeps the retained `bridge/devices`,
`bridge/info` and `bridge/state`, each device's latest message and its availability, across
sessions, so a console that polls reads memory. paho-mqtt is imported only when a transport is
built.

A device's battery, link quality and last seen are its latest report since the gateway server
started: after a restart, a sleeping sensor shows none until it next reports.

The cache holds only the devices Zigbee2MQTT lists. Each new `bridge/devices` carries a renamed
device's messages to its new name, matched by IEEE address (Zigbee2MQTT publishes the list before
it answers a rename, and a rename made elsewhere arrives the same way), and drops every name it
does not give (a removed device, one that left, a topic that is no device), a device's messages go
as soon as its removal is answered, so a new device given its name starts with none, and between
two lists at most 1,024 names are kept, names the list does not give going first.

## No secret leaves: the network key, passwords, PINs and codes

`bridge/info` carries Zigbee2MQTT's configuration, which holds the network key (and the broker's
password), and a device's own messages can carry codes a person set or typed: a lock's user PINs
(`users: {<slot>: {status, pin_code}}`), a keypad's `action_code`. The network read is built field
by field and never passes the configuration, and everything else passed through (device state,
exposes, the coordinator's firmware details, request answers) has every key that names a secret
removed at any depth, for every role, owners included (`scrub`). A key names a secret when one of
its words (snake_case, kebab-case or camelCase, singular or plural) is `key`, `password`,
`passwd`, `passphrase`, `secret`, `token`, `credential` or `rfid`, or ends in `code` or `pin`: a
pattern, not a list, since each Zigbee2MQTT converter names its codes its own way. A `code` right
after a word that names what a device reports about itself (`error_code`, `fault_code`,
`status_code`, `country_code`, `date_code` and the like) passes. The tests check every route's answer, for each role, for
the key and for a lock's PINs.

## API

Reads need a viewer; every write needs an operator, and anyone below gets 403 with nothing sent.
A viewer is not shown the coordinator's IEEE address, a hardware address of the gateway's own
radio. Every answer is the gateway's `{meta, data}` envelope. Zigbee2MQTT unreachable, or
offline by its own `bridge/state`, is 503 (`urn:problem-type:zigbee-unavailable`), a request it
does not answer in 10 s is 504, one it refuses is 502 with its own words.

| Route | Request | `data` |
|---|---|---|
| `GET /devices` | | `{devices: [ZigbeeDevice]}`, the coordinator left out |
| `GET /devices/{ieee}` | | `ZigbeeDevice` plus `state` (raw JSON, or null) and `exposes` (as Zigbee2MQTT gives them); 404 for an address no device has |
| `GET /network` | | `online`, `version`, `commit`, `coordinatorType`, `coordinatorIeeeAddress`, `coordinatorFirmware`, `coordinatorMeta`, `channel`, `panId`, `extendedPanId`, `permitJoin`, `permitJoinEndsAt` |
| `POST /permit-join` | | `{seconds: 120, endsAt}`: joining opens for a fixed 120 s |
| `POST /devices/{ieee}/rename` | `{name}` | `{message}`; 422 for a name that cannot be a topic, 409 for one a device has |
| `POST /devices/{ieee}/remove` | `{force}` | `{message}`; `force` drops a dead device without asking it to leave |
| `POST /devices/{ieee}/interview` | | `{message}` |
| `POST /devices/{ieee}/reconfigure` | | `{message}` |

A `ZigbeeDevice` is `ieeeAddress`, `friendlyName`, `type`, `model`, `vendor`, `description`,
`supported`, `powerSource`, `battery`, `linkQuality`, `lastSeen` (Zigbee2MQTT's when it reports
one, else when the gateway last heard the device), `availability` (when Zigbee2MQTT's availability
check is on), `interviewState` and `disabled`. `{ieee}` is `0x` and 16 hex digits.

Each write is one Zigbee2MQTT request on `<base>/bridge/request/<name>` (`permit_join`,
`device/rename`, `device/remove`, `device/interview`, `device/configure`) with a fresh
`transaction`, answered on `bridge/response/<name>` with the same one.

A device's name is its MQTT topic under the base topic, so a rename is refused with 422
(`urn:problem-type:zigbee-bad-name`), before Zigbee2MQTT is asked, when the name holds `/`
(Zigbee2MQTT takes one, but this API keeps each name a single topic level, so it can never end in
`/set`, `/availability` or an endpoint number), `+` or `#`
(MQTT's wildcards), a control character or a Unicode noncharacter (as Zigbee2MQTT refuses), or a
leading or trailing space, or is `bridge`. A name another device already has, or another
device's IEEE address, is 409 (`urn:problem-type:zigbee-name-in-use`); the device's own address is
422 too, since Zigbee2MQTT refuses it, and the name it has already is 200 with nothing sent.

## Running Zigbee2MQTT

[`deploy/zigbee/compose.zigbee.yml`](../../deploy/zigbee/compose.zigbee.yml) is a compose overlay
with two services beside the gateway's: `zigbee2mqtt`, and `mosquitto`, a broker on
`127.0.0.1:1883` that takes only two users, each by its own password: `zigbee2mqtt`, which reads
and writes the base topic, and `gateway-server`, which reads it and publishes only Zigbee2MQTT's
requests (`<base>/bridge/request/#`). So no other process on the gateway reads `bridge/info`,
which carries the network key, or sends Zigbee2MQTT a request past the gateway's roles. It points
gateway-server at the broker as its user (`ZIGBEE_MQTT_URL`) and at the radio files (`RADIO_DIR`). `install.sh --radio zigbee` sets
it up (the deploy [README](../../deploy/README.md), "Zigbee").

zigbee2mqtt runs while the 2.4 GHz radio's file (`/opt/nodescale/radio/2p4ghz.conf` on an
installed gateway) says `PROTOCOL=zigbee`, and otherwise idles holding no serial port. Its
entrypoint hands the file's `CHANNEL` and `TX_POWER`, and these settings from `.env`, to
Zigbee2MQTT:

| Variable | Default | What it is |
|---|---|---|
| `ZIGBEE_SERIAL_PORT` | `/dev/ttyACM0` | The coordinator's serial device; a `/dev/serial/by-id/` name works too. It is the only device of the host's the container is given, and it must be there whenever the container starts: a udev rule `install.sh` adds starts zigbee2mqtt each time it appears (the deploy README, "Zigbee"). The rule names the port as `install.sh` ran: after changing this, run `install.sh --radio zigbee` again, which `nodescale-gateway status` warns of until then |
| `ZIGBEE_MQTT_PASSWORD`, `ZIGBEE_MQTT_GATEWAY_PASSWORD` | none | The broker's passwords for Zigbee2MQTT and for gateway-server; without both the broker idles. `install.sh --radio zigbee` sets random ones |
| `ZIGBEE_ADAPTER` | `ember` | Zigbee2MQTT's adapter type for the coordinator: `ember`, `zstack`, `deconz`, `zigate` or `zboss` |
| `ZIGBEE_BAUD` | `115200` | The serial port's baud rate |
| `ZIGBEE_RTSCTS` | `false` | Hardware flow control on the serial port |

So any coordinator Zigbee2MQTT supports works, a USB stick included. Zigbee2MQTT makes the
network's key and PAN IDs itself on its first start (`GENERATE` in the seed configuration) and
keeps them in `zigbee/data/`, which is root's alone: keep that folder, or every device must be
paired again.

### Zigbee2MQTT's licence

Zigbee2MQTT is licensed under the GPL-3.0; its source is at
[github.com/Koenkk/zigbee2mqtt](https://github.com/Koenkk/zigbee2mqtt). NodeScale does not
include it: the overlay runs the project's own image, `koenkk/zigbee2mqtt`, pulled from Docker Hub
and pinned by digest, and this pack reaches it only over MQTT. Nothing of Zigbee2MQTT is vendored,
linked or copied into NodeScale ([`THIRD-PARTY.md`](../../THIRD-PARTY.md)).

## Tests

```bash
(cd gateway/gateway-server && uv run pytest tests/unit/packs/zigbee)
(cd packs/zigbee/web && pnpm typecheck && pnpm lint && pnpm test)
bash deploy/tests/test_zigbee_entrypoint.sh
bash deploy/tests/test_mosquitto_entrypoint.sh
bash deploy/tests/test_zigbee_coordinator.sh
```
