<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Integration Test Fixtures Guide

This directory contains test fixtures for integration testing of the IoT Gateway mesh network.

## Overview

Integration tests need to simulate IoT nodes for testing gateway functionality. This guide explains when to use each available fixture or production mock implementation.

## Available Fixtures

### SimpleMockNode (Data-Only Testing)

**File**: `simple_mock_node.py`
**Purpose**: Lightweight mock for testing data structures and API serialization
**When to use**:
- Testing API response serialization
- Testing data transformations
- Testing database models
- No network communication needed

**Example**:
```python
from tests.integration.fixtures.simple_mock_node import SimpleMockNode

# Create a data-only mock node
node = SimpleMockNode("test-node-1", "AA:BB:CC:DD:EE:FF")
node.set_temperature(0, 25.5)
node.set_battery_voltage(3.7)

# Access data directly (no network calls)
temp = node.temperatures[0]
battery = node.battery_voltage
```

**Capabilities**:
- ✅ Store temperature data
- ✅ Store battery voltage
- ✅ Simulate node state
- ❌ No CoAP server
- ❌ No UDP discovery
- ❌ No network communication

---

### Scenario mock nodes (Full Protocol Testing)

**Files**: `src/simulation/mock/` (node classes, `NodeFactory`, `MockNetwork`) and
`src/simulation/mock/mesh_bus.py` (the in-memory mesh the nodes and the gateway share)
**Purpose**: The nodes the mock fleet runs, with UDP discovery, registration and CoAP responses
**When to use**:
- Testing auto-discovery and registration
- Testing the poll path end to end
- Anything that should behave like the dev mock fleet

The simplest route is the e2e harness (`tests/e2e/README.md`): it boots the app with a scenario's
nodes on the in-memory bus, and `harness.advertise()` / `harness.poll()` drive discovery and
polling. To build nodes by hand, create them with `NodeFactory.create_node(...)` on
`MockCoAPRPC` / `MockUDP6RPC` servers from `src/simulation/mock/mesh_bus.py`, each at its own
`mock_node_addr(i)`; `tests/e2e/conftest.py` is a worked
example. The bus is a process singleton, so reset it around each test with
`InMemoryMeshBus.reset()`.

---

### MockNodeCoAPServer (CoAP Protocol Testing)

**File**: `mock_coap_server.py`
**Purpose**: Wraps SimpleMockNode in a real CoAP server
**When to use**:
- Testing CoAP protocol specifically
- Testing gateway polling without discovery
- Localhost-only testing with controlled port allocation

**Example**:
```python
from tests.integration.fixtures.simple_mock_node import SimpleMockNode
from tests.integration.fixtures.mock_coap_server import MockNodeCoAPServer

# Create data mock
mock_data = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")

# Wrap in CoAP server
server = MockNodeCoAPServer(mock_data, port=5700)
await server.start()

# Server now responds to CoAP get requests at port 5700
```

**Capabilities**:
- ✅ Real CoAP server
- ✅ Responds to get requests
- ✅ Controllable port allocation
- ✅ Uses SimpleMockNode for data
- ❌ No UDP discovery (enable_discovery is stub)
- ❌ Does not register with gateway

---

## Decision Tree

```
Do you need network communication?
├─ NO → Use SimpleMockNode
│      (data-only, no servers needed)
│
└─ YES → Do you need auto-discovery?
   ├─ YES → Use scenario mock nodes (src/simulation/mock)
   │       (full UDP + CoAP on the in-memory mesh bus)
   │
   └─ NO → Use MockNodeCoAPServer
          (CoAP only, flexible port allocation)
```

## Common Patterns

### Pattern 1: Testing Gateway Discovery

Use the e2e harness, which runs scenario mock nodes on the in-memory mesh bus:

```python
@pytest.mark.e2e
async def test_nodes_register(harness):
    await harness.advertise()   # nodes hear the advertisement and register
    await harness.poll()        # the gateway polls them over CoAP
```

### Pattern 2: Testing Gateway Polling (without discovery)

Use **MockNodeCoAPServer**:

```python
# Create mock data
node_data = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
node_data.set_temperature(0, 25.5)

# Wrap in CoAP server
server = MockNodeCoAPServer(node_data, port=5700)
await server.start()

# Manually register node with gateway
gateway.register_node("AA:BB:CC:DD:EE:FF", "coap://[::1]:5700")

# Gateway can now poll the node
```

### Pattern 3: Testing API Serialization

Use **SimpleMockNode**:

```python
# Create data-only mock
node = SimpleMockNode("test-node", "AA:BB:CC:DD:EE:FF")
node.set_temperature(0, 25.5)
node.set_battery_voltage(3.7)

# Test serialization directly
data = node.to_dict()
assert data["temperatures"][0] == 25.5
```

## Port Requirements

### MockNodeCoAPServer

- **Node CoAP**: Flexible - specify any port
- **No UDP**: Does not participate in discovery

## Cleanup Best Practices

Always cleanup resources in test finally blocks:

```python
try:
    # Test code here
    pass
finally:
    # Stop mesh service
    await mesh_service.stop()

    # Shutdown CoAP contexts
    if coap_rpc._context:
        await coap_rpc._context.shutdown()

    # Close UDP transports
    if udp_rpc._transport:
        udp_rpc._transport.close()

    # Wait for OS to release ports
    await asyncio.sleep(2.0)  # Longer for standard ports (5683, 2113)
```

## Hybrid mock helpers

`mock_hybrid_setup.py` holds `create_hybrid_mock_nodes()` and the `hybrid_mock_setup` fixture, which start several MockNodeCoAPServer instances on a `MockUDPTransport`. For a new test, choose by need:

- **Need discovery?** → Use the e2e harness or scenario mock nodes
- **Just polling?** → Use MockNodeCoAPServer or helper function
- **Data only?** → Use SimpleMockNode

---

**Related Files**:
- `src/simulation/mock/` - Scenario mock nodes, `NodeFactory`, `MockNetwork`
- `src/simulation/mock/mesh_bus.py` - In-memory mesh bus and mock RPC servers
- `simple_mock_node.py` - Data-only fixture
- `mock_coap_server.py` - CoAP server wrapper
- `mock_hybrid_setup.py` - Hybrid mock helpers (several CoAP servers on a mock UDP transport)

## Real-aiocoap Test Harness

`src/testing/coap_test_harness.py` provides fixtures and a `FaultNode`
running a real `aiocoap` context. Use this for any test that needs to
verify behavior under realistic aiocoap exception wrapping (NetworkError
strips errno from str(); LibraryShutdown is sibling of NetworkError; etc.).

### When to use
- Verifying transport-level error handling (errno detection,
  LibraryShutdown propagation, NSTART slot freeing on cancellation)
- Race conditions during `restart_context()`
- Response-code surfacing from CoAP 4.xx/5.xx codes
- Anything that the existing mock `MockCoAPRPC` cannot reproduce
  faithfully

### Linux-skip markers
Tests using dual-stack `::` binding or SO_REUSEPORT immediate-rebind
are Linux-only. Mark them:

```python
@pytest.mark.integration
@requires_linux_dual_stack
async def test_dual_stack_thing(coap_rpc_server_dualstack):
    ...
```

Local-dev macOS skips them; CI on Linux runs them.

### Fixtures
- `coap_rpc_server` — real CoAPRPC bound to `::1:<free_port>`
- `coap_rpc_server_dualstack` — same bound to `::` (Linux-only)
- `coap_rpc_client` — real CoAPRPC client context
- `fault_node` — single FaultNode with configurable behavior
- `fault_node_factory` — async factory for tests needing >1 node
- `free_port` — picks a free IPv6 port on `::1`
- `assert_nstart_freed(client, uri, timeout)` — functional NSTART check
- `advance_clock(seconds)` — monkey-patches epoch and monotonic together
