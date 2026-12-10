<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The e2e harness

`E2EHarness` (`_harness.py`) boots a **whole gateway-server FastAPI app in-process**, drives mock
mesh nodes, and lets a test assert on the REST API: *device data → CoAP/CBOR → ingestion pipeline →
Store/DB → REST endpoint*. Mesh transport is replaced by an in-memory bus (no sockets); everything
above it is real: the CBOR codec, the ingestion pipeline, the persistence layer, the routers.

This folder holds the harness and the `harness` fixture. The framework's own tests that need a
booted app build the harness directly with the reference application (see
`tests/integration/features/`); an e2e suite kept outside this tree, such as a pack's, takes
the fixture.

## Building a harness

```python
from src.composition.demo import create_app
from tests.e2e._harness import E2EHarness

harness = E2EHarness(use_test_clock=True, scenario="demo_default", app_factory=create_app)
await harness.start()
try:
    await harness.advertise()          # one discovery cycle; waits for nodes to register
    await harness.poll()               # one poll → full ingestion pipeline → Store/DB
    resp = await harness.client.get("/api/v1/nodes")
    assert resp.status_code == 200
finally:
    await harness.shutdown()
```

The `harness` fixture (`conftest.py`) does the same: it boots the reference application on the
`demo_default` scenario. Override the scenario, or the clock, by indirect parametrize:

```python
@pytest.mark.parametrize("harness", ["demo"], indirect=True)          # named scenario
@pytest.mark.parametrize("harness", [{"scenario": "x", "use_test_clock": True}], indirect=True)
```

`asyncio_mode = auto` is set in `pytest.ini`, so `async def` tests need no `@pytest.mark.asyncio`.

### Login on

By default the harness boots with `DEV_DISABLE_AUTH=true`, so every request is the owner `dev`: a
test of a protected route proves nothing about who may call it. For anything a permission or the
actor could change, turn login on (dict form only, or `auth=True` when building it). The harness
writes a users file with one account per role (`admin`, `operator`, `viewer`), boots the real
auth middleware, and `await harness.login("operator")` signs in through the login route.

## Driving a node: `NodeHandle`

`harness.node("tst_node-1")` returns a `NodeHandle` (`_node_handle.py`). Its verbs are synchronous
unless marked `await`, and take effect on the **next `await harness.poll()`**.

| Verb | Effect |
|---|---|
| `online()` / `offline()` | respond / stop responding to polls |
| `await simulate_port_closed()` | next poll raises ECONNREFUSED → stuck-transport context reset |
| `await simulate_unreachable()` | bare transport error → HTTP 502 path |
| `configure_command_response(code, payload=b"")` | force next `cmd` RPC to a non-success CoAP code |
| `set(feature_set, prop, value)` | **raw escape hatch**: any property of a registered feature set |
| `set_alarm(bit, active=True, feature_set=...)` | `{fs}.alarms_active` bit + `{fs}.alarm` |
| `clear_alarm(bit, feature_set=...)` | clears the active bit, sets `alarms_rtn` |
| `set_env_reading(air_temp=, humidity=)` | the reference sensor's `envsns` readings |
| `set_battery_soc(pct)` / `set_power(v_bat=, i_bat=)` | `pwr.batSoc` / `pwr.vBat`, `pwr.iBat` |

A product whose packs add node kinds sets `E2EHarness.node_handle_class` to a `NodeHandle`
subclass carrying their verbs.

## Other harness verbs

| Verb | Effect |
|---|---|
| `harness.client` | `httpx.AsyncClient` for the running app (ASGI, no socket) |
| `harness.gateway`, `harness.app` | live `MeshGateway` / FastAPI instances |
| `await harness.restart_gateway()` | reboot the app; nodes, DB and bus survive: **re-read via `harness.*`**, captured locals go stale |
| `harness.advance_time(s)` / `advance_time_minutes(m)` | move the TestClock (requires `use_test_clock=True`) |
| `await harness.enable_tag_scanning_on_node(id)` / `await add_tag_to_node(id, mac, rssi)` | BLE asset-tag simulation |

## Patterns

- **Always `await harness.poll()` after a `NodeHandle` mutation** before asserting: overrides apply
  on the next poll, not immediately.
- Assert on REST JSON (`resp.json()["data"]…`). Responses use a `CamelModel` envelope (`data`,
  `meta.requestId`); snake_case Python fields serialize as camelCase.
- Use `AsyncClient` (via `harness.client`), never `TestClient`.
- One workflow per test; tests are independent (a fresh harness each).

## The clock

The `harness` fixture installs a **TestClock by default**. Sleeps yield and return instead of
costing real seconds, and `clock.now()` is frozen until a test moves it with
`harness.advance_time(60)`. A test that genuinely needs real elapsed time (a trend series keyed by
timestamp, a quiet window, an epoch-armed scheduler) opts out, with a comment saying why:

```python
@pytest.mark.parametrize("harness", [{"use_test_clock": False}], indirect=True)
```

If a test fails only under the default clock, it either needs `advance_time()` (it was waiting for
logical time) or the opt-out (it was measuring real duration). Don't reach for the opt-out first.

## Debugging

- Test hangs: the suite bounds every test at 600 s (`timeout_method = thread`), with a
  faulthandler stack dump at 540 s, so a hang names itself. Use `@pytest.mark.timeout(...)` on a
  test that legitimately needs longer.
- Teardown `RuntimeError: gateway-server shutdown left N service(s) stuck: …`: a background service
  ignored its shutdown. The CRITICAL log just above it names the service and prints the stacks of
  the tasks still alive; it is almost always a loop that swallowed its cancellation.
- Stale references after `restart_gateway()`: always read `harness.gateway` / `harness.app` fresh.
