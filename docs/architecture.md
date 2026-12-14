<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Architecture

NodeScale has four parts: **nodes** in the field, a **mesh** that joins them, a **gateway** on
site, and the **console** and **agents** that read and change the site through the gateway. One
**data model** describes everything a node reports and accepts, and every part is generated from
it or reads it. A product adds **packs** to this, and the reference application in this
repository is one pack (`demo`), a temperature and humidity sensor.

```
 node (microcontroller)      mesh                 gateway (Linux)                      people and agents
 ┌──────────────────┐                         ┌──────────────────────────────┐
 │ Python app       │                         │ border router (wsbrd / OTBR) │
 │ MicroPython VM   │   Wi-SUN or Thread      │ poll loop ── twin ── alarms  │   HTTP   console (browser)
 │ C core: data     │ ◄────── IPv6 ───────►   │ REST API, facts API          │ ◄──────► agent host (/mcp)
 │ model, CoAP, OTA │   UDP 2112/2113,        │ users, firmware, packs       │
 └──────────────────┘   CoAP 5683             └──────────────────────────────┘
```

## The data model

[`shared/features_desc.py`](../shared/features_desc.py) assembles the model from one fragment per
pack: the platform's [`shared/features_core.py`](../shared/features_core.py) and the reference
application's [`packs/demo/features_demo.py`](../packs/demo/features_demo.py), linked into
`shared/` beside the entry point that imports it. A fragment declares
**feature sets** (groups of properties under one integer key), each property's key, type, access
and default, and the alarm bits. Its display facts (labels, units, ranges, enum labels, the alarm
block) are in a spec file beside it, such as the demo pack's
[`packs/demo/demo.spec.json`](../packs/demo/demo.spec.json). Keys are permanent: the
lock files ([`shared/feature_allocation.lock.yaml`](../shared/feature_allocation.lock.yaml), and
each pack's own, such as [`packs/demo/feature_allocation.lock.yaml`](../packs/demo/feature_allocation.lock.yaml))
record every key and tombstone.

From the model come the node's C tables, the MicroPython modules an app imports, the gateway's
decoder, and (through the gateway's OpenAPI document) the console's API types.

## Nodes

A node is a microcontroller that runs the core, on a board a port supports. A board can pair the
main (radio) processor that runs the node with a coprocessor behind it on a UART link; the reference
board, for example, does this.
[`ports/README.md`](../ports/README.md) lists the boards and how to add
one.

- **The C core** ([`firmware/core/`](../firmware/core/)) holds the data model, the CoAP server the
  gateway talks to, the node protocol (advertising and registering with a gateway), CBOR, the
  link to a coprocessor (`coproc_link/`) and firmware updates (`ota/`). A board plugs in through
  three seams: `core_port.h`, `net_port.h` and `crypto_port.h`.
- **The runtime** ([`firmware/runtime/`](../firmware/runtime/)) runs a MicroPython VM on the
  core. The node core every board builds (its console, CLI, supervisor, updates and MicroPython
  port) is [`firmware/node/`](../firmware/node/); each board's image projects are in
  `ports/<board>/`, and each mesh's node code in `ports/<mesh>/node/`
  ([`ports/wisun/node/`](../ports/wisun/node/), [`ports/thread/node/`](../ports/thread/node/)).
- **An app** is a Python program in a bundle (`.fpk`) the gateway sends to the node. It reads its
  sensors and sets properties in the data model; the core reports them. The reference app is
  [`packs/demo/apps/envsensor/`](../packs/demo/apps/envsensor/), and
  [`firmware/python/docs/AppGuide.md`](../firmware/python/docs/AppGuide.md) is the guide to
  writing one. The SDK and the `nodescale` command are in
  [`firmware/python/sdk/`](../firmware/python/sdk/).

[`firmware/docs/TheoryOfOps.md`](../firmware/docs/TheoryOfOps.md) is how a node
works, and [`firmware/docs/FirmwareDevGuide.md`](../firmware/docs/FirmwareDevGuide.md) how to
build it.

## The mesh and the wire protocol

Nodes join a Wi-SUN or Thread IPv6 mesh run by a border router on the gateway. A node advertises
itself on UDP 2112, registers with the gateway on UDP 2113, and from then on answers CoAP
requests on 5683: the gateway's poll (`get` and `fget`) carries the writes it wants applied and
gets back what changed. Firmware and app bundles go to nodes over TFTP, one at a time, or to many
at once over multicast. [`firmware/docs/GatewayProtocol.md`](../firmware/docs/GatewayProtocol.md)
is the protocol, and [`firmware/docs/MulticastUpdate.md`](../firmware/docs/MulticastUpdate.md) the
multicast updates.

## The gateway

The gateway server ([`gateway/gateway-server/`](../gateway/gateway-server/), Python and
FastAPI) is split by layer; [`gateway/gateway-server/AGENTS.md`](../gateway/gateway-server/AGENTS.md)
has the rules for each.

| Folder under `src/` | What it does |
|---|---|
| `mesh/` | Talks to nodes: the poll loop (`gateway.py`), the CBOR decoder (`codec.py`), the border routers (`border_router/`: Wi-SUN, Thread and the mock). [`src/mesh/README.md`](../gateway/gateway-server/src/mesh/README.md) |
| `core/` | The domain: devices and their twins (what each node reported, and what the gateway wants it to hold), alarms, users and sign-in, firmware and multicast updates |
| `infrastructure/` | The database, settings, the radio, pack loading |
| `api/` | The HTTP routes, their roles and schemas |
| `composition/` | Builds an app from the platform and a list of packs: `contract.py` is the pack contract, `demo.py` the reference application |
| `packs/demo/` | The reference application's gateway code |
| `packs/zigbee/` | The Zigbee pack's gateway code: the bridge to Zigbee2MQTT and the `/api/v1/zigbee` routes |
| `simulation/` | The mock mesh: mock nodes that answer the same protocol, and the scenarios that place them |
| `cli/` | The gateway's commands: serving, setup codes, the mock mesh |

Each node has a **twin**: the values it last reported beside the values the gateway wants it to
hold. A write from the console or an agent changes the wanted value; the gateway re-sends it on
every poll until the node reports it back.

With no radio, the gateway runs the mock mesh in the same process, so everything above the mesh
can be run and tested on one machine (`make demo` in the [README](../README.md)).

## Packs

A pack is what a product adds off the node: gateway code, console pages and cards, feature sets,
tables, agent topics. Its manifest, such as [`packs/demo/pack.yaml`](../packs/demo/pack.yaml),
names each piece, and its gateway code returns a `PackRegistration`
([`src/composition/contract.py`](../gateway/gateway-server/src/composition/contract.py)): its
routes, device kinds, alarm catalog, mock scenario. The platform reads only those fields; it never
names a pack.

## The console

The console is a React app served by the gateway. The platform's pages and components are in
[`@iot/web-platform`](../gateway/packages/core/web-platform/README.md) and `@iot/ui`
([`gateway/shared/`](../gateway/shared/)); a product's shell adds its packs' pages and cards.
The reference application's is its pack's web side, [`packs/demo/web/`](../packs/demo/web/). The
console's API types are generated from the gateway's OpenAPI document.

## Agents

The facts API (`/api/v1/facts/`) is one read surface for the console, a dashboard and an agent:
the site snapshot and each pack's agent topics. The agent core
([`gateway/packages/core/agent/`](../gateway/packages/core/agent/AGENTS.md)) turns it into a
small set of verbs, served over MCP by the agent host
([`gateway/apps/agent-host/`](../gateway/apps/agent-host/AGENTS.md)). The framework's guide
for agents is in `gateway/packages/core/agent/guide/`, and a pack's own topics in its `agent/`
folder. [`docs/agents/README.md`](agents/README.md) covers connecting an assistant.

## Deploying

A gateway runs as Docker Compose services: the gateway server, a reverse proxy in front of it on
port 8000, and with a radio the border router and the TFTP server.
[`deploy/README.md`](../deploy/README.md) covers the install, the services and updates.

## Next

- [`packs/demo/docs/walkthrough.md`](../packs/demo/docs/walkthrough.md) follows one reading of
  the reference application from the sensor to the console.
- [`adding-a-property.md`](adding-a-property.md) lists every file a new property touches, for
  any pack.
- [`CONTRIBUTING.md`](../CONTRIBUTING.md) lists the tests.
