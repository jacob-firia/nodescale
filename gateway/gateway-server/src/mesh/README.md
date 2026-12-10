<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# src/mesh — the mesh adapter (CoAP over Wi-SUN or Thread)

This folder is the complete gateway↔mesh interface: CoAP to the nodes, and in
`border_router/` one adapter per border-router stack (Wi-SUN's `wsbrd`,
Thread's `openthread`, and the mock mesh) behind one contract. If you're a
firmware engineer trying to understand what the gateway sends and receives
on the mesh, you can read every file in this folder and have the full
picture without leaving.

## What's in this folder

```
src/mesh/
├── __init__.py                   ← public API; cbor2-clean exports only (see below)
├── README.md                     ← you are here
│
├── service.py                    ← MeshService facade. The single entry point
│                                    the rest of the system uses to talk to the mesh.
│                                    Implements MeshServicePort (see Ports section).
│
├── gateway.py                    ← MeshGateway. The poll loop, advertisement loop,
│                                    registration handler, and offline detection.
├── node_proxy.py                 ← TransportNodeProxy. Per-node transport state.
├── broadcast_status.py           ← BroadcastStatusProvider: where every advertisement
│                                    reads its status word (a pack gives it; 0 without).
│
├── coap_rpc.py                   ← CoAP request/response client and server (port 5683).
├── udp6_rpc.py                   ← UDP6 multicast/registration (ports 2112/2113).
├── transport_health.py           ← The snapshots of the CoAP socket and the UDP6
│                                    listener the diagnostics read (MeshDiagnosticsPort).
├── udp_transport.py              ← Abstract UDP base + MockUDPTransport.
├── topology_client.py            ← The routing-graph reader every border-router adapter serves.
├── border_router/                ← The border-router seam: contract.py, one adapter per
│                                    stack (wsbrd.py, openthread.py, mock.py), factory.py.
│
├── features_desc.py              ← SYMLINK to shared/features_desc.py.
│                                    The canonical CBOR schema (8 feature sets).
├── feature_encoder.py            ← SYMLINK to shared/feature_encoder.py.
│                                    PropAccess, PropType, FeatureRegistry.
├── feature_codegen.py            ← SYMLINK to shared/feature_codegen.py.
│                                    The image's C and nodescale_features writer;
│                                    the gateway never imports it.
├── feature_data.py               ← Typed accessors over raw feature dicts.
│                                    ConnectionStatus, SyncStatus enums.
├── codec.py                      ← Python ↔ CBOR boundary. The SOLE coercion site
│                                    Float32 canonicalization at the
│                                    wire-ingress / HTTP-ingress boundaries.
│
├── ansi_term.py                  ← ANSI terminal color helpers used by gateway
│                                    debug logging output.
├── observability_decorators.py   ← @log_coap_rpc, @track_poll_performance.
│                                    Non-invasive instrumentation on RPC/poll calls.
├── traffic_logger.py             ← In-memory ring buffer of CoAP traffic events.
├── performance_monitor.py        ← Per-poll latency + throughput aggregation.
└── time_jump_detector.py         ← Wall-clock vs. monotonic clock guard
                                     (catches NTP corrections during polls).
```

## What you should read in what order

If you've never read this folder before, start here:

1. **`__init__.py`** — what's exported and why
2. **`service.py`** — the `MeshService` facade; understand what the gateway exposes
3. **`gateway.py`** — the `MeshGateway` polling/advertisement orchestration
4. **`coap_rpc.py`** + **`udp6_rpc.py`** — the wire I/O
5. **`codec.py`** — how Python data becomes CBOR bytes (and back)
6. **`feature_data.py`** + **`features_desc.py`** — the schema vocabulary

## What's NOT in this folder

The mesh slice does not implement these concerns — they live elsewhere:

- **Property sync state machine** (PENDING / SENT / SYNCED / OFFLINE)
  → `src/core/devices/use_cases/property_sync_manager.py`
- **Twin Wins convergence** (an unconverged desired value rides every poll until the wire echo matches it)
  → same file as above
- **Auto-commissioning of new nodes**
  → `src/core/commissioning/use_cases/commands/auto_commission.py`
- **Alarm classification from feature data**
  → `src/core/alarms/use_cases/alarm_manager.py`
- **What the advertisement's status word means, and when it changes**
  → the pack that gives `PackRegistration.broadcast_status_provider`; it calls
  `MeshGateway.broadcast_word_changed()` when the word changes

The slice exposes ports for the rest of the system to consume:

- **`MeshServicePort`** — what the rest of the system uses to talk to the mesh.
  Currently defined in `src/core/devices/ports.py`. `MeshService`
  from this slice satisfies it.
- **`TransportNodeView`** — view type used by `MeshServicePort`.
  Currently in `src/core/devices/ports.py`.
- **`BroadcastStatusProvider`** — where every advertisement reads its status
  word. Defined in `broadcast_status.py`; a pack gives the product's, and
  `NullBroadcastStatusProvider` (always 0) stands in when none does.

## Convention: importing from src/mesh

**Application code should import from the curated public API:**

```python
from src.mesh import CoAPTrafficLogger, PropAccess, FEATURES, coerce_domain_properties
```

**Direct module imports** (`from src.mesh.gateway import MeshGateway`) are reserved
for:

- Code inside this slice (intra-slice imports)
- Simulation peers (`src/simulation/`) which are peers on the wire
- Tests
- Infrastructure wiring (the lifespan in `src/app.py`) where the
  live transport classes must be instantiated

If you find application code (`src/core/<ctx>/use_cases/...`) importing
`from src.mesh.coap_rpc` or `from src.mesh.gateway` outside of those contexts,
that's a bug — file a ticket. Application code should depend only on the curated
public API.

## Curated public API vs direct imports

`__init__.py`'s `__all__` curates five categories of exports: port interfaces
(`MeshServicePort`, `TransportNodeView`); schema vocabulary
(`FEATURES`, `PropAccess`, `PropType`, `ConnectionStatus`, `SyncStatus`, `NODE_SET`,
`FEATURE_KEY_NODE`, and accessor helpers); observability concretes
(`CoAPTrafficLogger`, `PerformanceMonitor`,
`TimeJumpDetector`, `TimeJumpEvent`); the codec entry point (`coerce_domain_properties`);
and minor helpers (`create_feature_data`, `get_registry`, etc.). See `__init__.py`
for the authoritative list. This keeps domain modules that do `from src.mesh import X`
free of any `cbor2` dependency at module-load time, satisfying the `domain_purity`
importlinter contract.

The following are intentionally **NOT** re-exported from `__init__.py`:

- **`MeshService`** (`service.py`) — live transport facade; imports `cbor2` transitively
- **`MeshGateway`** (`gateway.py`) — the poll/advertise orchestrator; also cbor2-tainted
- **`@log_coap_rpc`** / **`@track_poll_performance`** (`observability_decorators.py`) —
  instrumentation decorators; also cbor2-tainted

Callers needing these import them directly:

```python
# cbor2-clean schema vocabulary — safe for domain modules
from src.mesh import CoAPTrafficLogger, PropAccess, FEATURES, coerce_domain_properties

# Live transport classes — import directly (cbor2 tainted, infrastructure only)
from src.mesh.service import MeshService
from src.mesh.gateway import MeshGateway
from src.mesh.observability_decorators import log_coap_rpc, track_poll_performance
```

See the docstring in `__init__.py` for the authoritative explanation of the split.

## CBOR boundary

The codec (`codec.py`) is the **sole** Python↔CBOR coercion site.
Architecture invariant test
`test_invariant_9_codec_is_sole_coercion.py` mechanically enforces part of this
intent: it blocks any `src/` module from importing a `coerce_property_value`
helper or defining/importing a `round_firmware_version` helper. The broader
architectural commitment (codec as the only coercion path) holds project-wide;
those two helpers are the specific paths the test guards.

Three boundary functions are exposed:

- `coerce_domain_properties(data)` — **HTTP ingress.** Type coercion + float32
  canonicalization. Used by the validation path before anything reaches the
  domain layer (symmetric with wire-ingress).
- `encode_outbound(data)` — **wire egress.** Key translation + float32
  quantization. Used by `MeshGateway.poll_node()`.
- `decode_inbound_partial(data)` — **wire ingress, production.** Key translation
  + float32 canonicalization. Returns a `PartialDecode` named tuple
  `(decoded, unknown_keys, coercion_failures)`: unknown property keys are
  skipped and named in `unknown_keys` as `{str(feature_key): message}`; a known
  key whose value will not coerce (e.g. a malformed sparse delta) is dropped on
  its own and named in `coercion_failures` as `{"feature.prop": "ExcType: msg"}`
  — every sibling property still lands. The calling `MeshGateway.poll_node`
  records both to ErrorStore (component `"mesh.codec"`, severity `MEDIUM`;
  error code `"schema_mismatch"` per poll for unknown keys, `"decode_error"`
  throttled per (node, property) for dropped values).
  Used by `MeshGateway.poll_node()` after CoAP response.

`decode_inbound_partial` and `encode_outbound` read a node through its
`NodeSchema` (`learned_sets.py`, built per poll by `codec.node_schema`): the
compiled sets first (the core's, then the node's pack's), then the sets the
gateway learned from the application bundle the node runs (its `app.hash`, or
its goal `app.set` while on trial). A compiled set always wins its key, so a node
with no application reads through its compiled sets alone. A learned set is rebuilt as a
`FeatureSet` from its schema blob, its array sizes and initial values with it,
so coercion and sparse deltas treat it as they do a compiled set. The core's
featSets prune reads the same learned sets, or it would delete their data on
every poll. Writes to a learned set are not encoded.

There is also `decode_inbound(data)` — the **strict** wire-ingress variant that
raises `KeyError` on any unknown feature-set or property key instead of recording
to the side channel. Used in tests and anywhere fail-fast behavior on schema
mismatches is required.

## Mesh ports and protocols

| Port | Protocol | Direction | Purpose |
|------|----------|-----------|---------|
| 2112 | UDP IPv6 | Gateway → Nodes | Multicast advertisement (discovery) |
| 2113 | UDP IPv6 | Nodes → Gateway | Registration RPC (node joins) |
| 2114 | UDP IPv6 | Gateway → Nodes | Multicast FOTA fragments, only while a campaign runs |
| 5683 | CoAP | Gateway ↔ Nodes | Property get/set with CBOR encoding |

The ports listen on every interface (`::`), the LAN's included: a mesh's address is not fixed
(wsbrd takes its own from the radio), one CoAP socket polls every mesh, and Linux delivers a
datagram for a local address whichever interface it arrives on, so a bind to the mesh address
would keep nothing out. What keeps the LAN out is the registration check: a registration moves a
node's record to the address it came from, so one from a source no mesh holds is refused, counted
(`MeshGateway.registrations_refused`, and an error record `mesh.registration_off_mesh` once per
address per interval) and acted on in no way. A source is a mesh's when a prefix of a mesh's
interface holds it; a link-local source, when its scope id names a mesh's interface
(`interface_prefixes.source_in_meshes`). An in-memory mesh, which nothing off the host reaches,
is not checked.

Neither listener decodes a request larger than 1280 bytes (`rpc_limits.MAX_RPC_REQUEST_BYTES`, the
IPv6 minimum MTU): the registration listener drops it, the CoAP RPC resource answers 4.13. A CBOR
map whose keys all hash alike costs CPU with the square of its size, and a node's requests are a
few dozen bytes and its replies at most 1024.

The wire format (the advertisement, registration, the verbs, their arguments and replies, and the
timing) is `firmware/docs/GatewayProtocol.md`. How the gateway schedules polls and tracks nodes is
`gateway.py` (the sweep, registration, offline and routed-node seeding) and `mesh_sweep.py` (each
mesh's tuning and poll cycles).
