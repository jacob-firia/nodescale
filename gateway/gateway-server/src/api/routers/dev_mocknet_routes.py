# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MockNet control endpoints using in-process MockNetManager.

All node/scenario operations delegate directly to the MockNetwork
instance held by MockNetManager — no HTTP proxy, no cross-process calls.

## Per-node command surface

POST /api/v1/dev/mocknet/nodes/{device_id}/command accepts the core's
commands, below (``_CORE_COMMAND_HANDLERS`` in ``src/simulation/mock/network.py``),
and the verbs the product's packs give their node kinds (``mock_verbs``), which
are documented beside their handlers in the pack.

Generic (any node):
- set_property, set_online, set_power, set_utc_sync,
  set_elevation, drop_writes, restore_writes, reset
- set_battery                 # args: soc (0-100), v_bat (V, optional); sets the battery
                              # state the node reports until reset
- set_link_quality            # args: delay_ms (number or [min, max]), loss_rate;
                              # {} restores a perfect link (in-memory mesh only)

Asset-tag-specific (when node has ``tag_scanning: true``):
- add_tag_observation         # args: tag (mac or name), rssi
- remove_tag_observation      # args: tag
- set_tag_rssi                # args: tag, rssi
- clear_tag_observations      # args: -
- set_tag_scan_enabled        # args: enabled (bool)
- set_tag_rssi_thresh         # args: rssi
- set_tag_timeout             # args: seconds
- set_tag_scan_interval       # args: ms
- advance_tag_clock           # args: seconds
- trigger_tag_scan_fault      # args: set (bool) — the firmware does not
                              # raise this alarm; the verb exists for the mock only

## Test-isolation routes

- POST /reset-tag-registry          # empty AssetTagRegistry (no eviction in V1)
- POST /reset-gateway-state         # clear PSM sync states + node-* nv_config
- DELETE /world-tags/{mac}          # unregister a world tag

## Commission route (for e2e testing)

- POST /nodes/{id}/commission       # write node.commissioned=True and lat/lon to the node

## Fleet control route

- POST /fleet/command            # body {"command": "fleet_offline"|"fleet_online"|"fleet_link_quality", "args": {...}}
                                 # fleet_offline accepts args.auto_restore_after_seconds
                                 # fleet_link_quality accepts args.delay_ms, args.loss_rate
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, create_model

from src.api.authz.require import min_role
from src.api.dependencies import get_asset_tag_registry, get_mesh_service, get_mocknet_manager
from src.api.schemas import MockNetFleetCommandRequest, MockNetNodeCommandRequest, MockNetToggleRequest  # noqa: TC001
from src.api.schemas.dev import (
    MockNetCommandAndWaitResponse,
    MockNetCommandResponse,
    MockNetFleetCommandResponse,
    MockNetGatewayStateResetResponse,
    MockNetNodeListResponse,
    MockNetNodeSummary,
    MockNetReceivedWrite,
    MockNetReceivedWritesClearResponse,
    MockNetReceivedWritesResponse,
    MockNetResetResponse,
    MockNetScenarioInfo,
    MockNetScenarioListResponse,
    MockNetStartScenarioResponse,
    MockNetStatusResponse,
    MockNetTagRegistryResetResponse,
    MockNetToggleResponse,
)
from src.composition.response_models import composed_response_model
from src.core.auth.roles import Role
from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.core.devices.node_queries import (
    get_all_configs,
    get_commissioned,
    get_config_by_device_id,
)
from src.core.devices.records import NodeConfig, PropertySyncSnapshot
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.response.json_safe import json_safe_value
from src.infrastructure.store.dependencies import get_store
from src.mesh.features_desc import NODE_SET
from src.simulation.mock.scenarios.loader import ScenarioLoader
from src.simulation.sim_random import reseed_simulation

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
    from src.core.shared.schemas.camel_model import CamelModel
    from src.infrastructure.store.store import Store
    from src.simulation.manager import MockNetManager

log = logging.getLogger(__name__)

# The routes every product serves the same; ``build_mocknet_router`` adds the
# ones that answer with a mock node's summary, whose model a pack may extend.
_routes = APIRouter()


class MockNetCommissionRequest(BaseModel):
    """Request body for the commission-node dev route."""

    model_config = ConfigDict(extra="forbid")

    lat: float = Field(..., ge=-90.0, le=90.0)
    lng: float = Field(..., ge=-180.0, le=180.0)


class MockNetCommissionResponse(BaseModel):
    """Response body for the commission-node dev route."""

    status: str


# Tunables for `_commission_scenario_observers`. NodeConfig auto-population
# happens after the in-memory mesh advertise → register cycle, so even though
# `manager.start_scenario` returns synchronously the configs may not exist for
# a moment. Five 200 ms polls covers normal in-memory dev runs without slowing
# down test scenarios that opt out of commissioning.
_COMMISSION_OBSERVERS_POLL_INTERVAL_S = 0.2
_COMMISSION_OBSERVERS_MAX_POLLS = 5

#: `node.lat` / `node.lon` are INT32 decimicrodegrees on the wire; requests
#: carry decimal degrees.
_DECIMICRODEGREES_PER_DEGREE = 1e7


async def _commission_scenario_observers(
    store: Store,
    mesh_service: Any,
    observer_node_ids: list[str],
) -> list[str]:
    """Write ``node.commissioned=True`` to the node of every device listed.

    Used when a scenario has ``commission_observers: true``. Preserves whatever
    auto-populated lat/lng the gateway gave each node. Idempotent — already
    commissioned rows are left alone. Returns the list of device IDs that were
    actually flipped (excludes already-commissioned and missing rows) so callers
    can log a useful summary.

    Polls for the NodeConfig because mesh registration is async; if a node's
    config never appears it is skipped (logged at WARNING).
    """
    flipped: list[str] = []
    for device_id in observer_node_ids:
        config: NodeConfig | None = None
        for _ in range(_COMMISSION_OBSERVERS_MAX_POLLS):
            config = get_config_by_device_id(store, device_id)
            if config is not None:
                break
            await asyncio.sleep(_COMMISSION_OBSERVERS_POLL_INTERVAL_S)
        if config is None:
            log.warning(
                "commission_observers: NodeConfig for node %r never appeared after %d polls; skipping",
                device_id,
                _COMMISSION_OBSERVERS_MAX_POLLS,
            )
            continue
        if get_commissioned(store, config.node_id):
            continue
        set_device_properties(
            store,
            mesh_service,
            config.node_id,
            {COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}},
            source=(SourceKind.SYSTEM, SourceSubsystem.DEV_FIXTURE),
            source_actor="dev/commission_observers",
        )
        flipped.append(device_id)
    return flipped


def _forget_sync_targets(store: Store, node_id: str, source: str) -> None:
    """Drop a node's durable property-sync rows.

    Clearing a device's *live* sync state leaves these rows: a stored target
    survives a poll carrying no live state, which is what stops an operator's
    map position being replaced by the device's own GPS reading.

    So a reset has to say it explicitly. Otherwise a target written by one test
    file outlives every later poll and no reset can reach it.

    Guarded on presence so a repeat call commits nothing.
    """
    if store.get(PropertySyncSnapshot, node_id) is not None:
        store.delete(PropertySyncSnapshot, node_id, source=source)


# ===========================================================================
# Status Endpoints
# ===========================================================================


@_routes.get("/status", response_model=ApiResponse[MockNetStatusResponse])
async def get_status(
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetStatusResponse]:
    """Get MockNet status.

    Returns the current state of the mock network including:
    - Whether it's running
    - Current scenario name
    - Node counts (total, online, offline)
    - Node counts by type
    """
    data = manager.get_status()
    return envelope(MockNetStatusResponse(**data))


# ===========================================================================
# Tag Registry Endpoints
# ===========================================================================


def _parse_mac(mac_str: str) -> int:
    """Accept colon-formatted (AA:BB:CC:DD:EE:FF) or 0x-prefixed hex.

    Returns the int form used internally by WorldTagRegistry. Raises
    ValueError on parse failure.
    """
    cleaned = mac_str.replace(":", "").replace("-", "").lower()
    cleaned = cleaned.removeprefix("0x")
    return int(cleaned, 16)


@_routes.post("/reset-tag-registry", response_model=ApiResponse[MockNetTagRegistryResetResponse])
async def reset_tag_registry(
    registry: AssetTagRegistry = Depends(get_asset_tag_registry),
) -> ApiResponse[MockNetTagRegistryResetResponse]:
    """Empty the gateway-side AssetTagRegistry.

    Test-isolation primitive. The V1 registry has no eviction, so without
    this endpoint, tags from one e2e test bleed into the next. Idempotent.
    """
    registry.clear()
    return envelope(MockNetTagRegistryResetResponse(status="ok"))


@_routes.delete("/world-tags/{mac}", status_code=204, response_class=Response, response_model=None)
async def delete_world_tag(
    mac: str,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> None:
    """Unregister a world tag by MAC.

    Accepts AA:BB:CC:DD:EE:FF (colons or hyphens), 0xABCDEF010001, or bare
    hex ABCDEF010001. Returns 404 if the MAC is not registered.
    """
    try:
        mac_int = _parse_mac(mac)
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail={"status": "error", "message": f"invalid MAC: {mac}"},
        ) from e

    network = manager._require_network()
    if network.world_tags.get_by_mac(mac_int) is None:
        raise HTTPException(
            status_code=404,
            detail={"status": "error", "message": f"world tag {mac} not found"},
        )
    network.world_tags.unregister(mac_int)


@_routes.post("/reset", response_model=ApiResponse[MockNetResetResponse])
async def reset_network(
    manager: MockNetManager = Depends(get_mocknet_manager),
    mesh_service: Any = Depends(get_mesh_service),
    store: Store = Depends(get_store),
) -> ApiResponse[MockNetResetResponse]:
    """Reset MockNet to initial state.

    Stops the current scenario and restarts the default scenario, then drops
    any staged ``node.commissioned`` goal left on a ``node-*``
    ``NodeConfig`` (e.g. by a prior ``mocknet_commission`` call). Without this
    second pass, a test that commissioned a mock node leaks the commissioned
    state into subsequent tests because ``manager.reset_network`` only restarts
    in-memory mock nodes — it doesn't touch the gateway-side persistent store.
    """
    try:
        await manager.reset_network()
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e

    # The scenario restart rebuilds every mock node reporting
    # `node.commissioned` false — its firmware boot value — so what remains to
    # clear is gateway-side: a prior `mocknet_commission` left a standing goal in
    # `nv_config` and a sync state that would push it straight back on the next
    # poll. Idempotent: only rows carrying the goal are rewritten.
    for config in get_all_configs(store):
        staged = (config.nv_config or {}).get(COMMISSIONED_FEATURE_SET) or {}
        if COMMISSIONED_PROPERTY not in staged:
            continue
        nv_config = dict(config.nv_config or {})
        nv_config[COMMISSIONED_FEATURE_SET] = {
            name: value for name, value in staged.items() if name != COMMISSIONED_PROPERTY
        }
        store.put(
            NodeConfig,
            config.node_id,
            replace(config, nv_config=nv_config),
            source="dev/reset_network",
        )
        mesh_service.clear_sync_states(config.device_id)
        _forget_sync_targets(store, config.node_id, "dev/reset_network")

    return envelope(MockNetResetResponse(success=True, message="MockNet reset to default scenario"))


def _preserved_placement(nv_config: dict[str, Any] | None) -> dict[str, Any]:
    """The one part of ``nv_config`` a reset must not erase: where the node is.

    ``auto_commission`` computes a pyramid position for each newly discovered
    node and stores it *only* in ``nv_config["node"]["lat"/"lon"]`` (INT32
    decimicrodegrees), where ``resolve_node_latlng`` reads it. It runs
    exactly once, at first advertisement, and nothing re-runs it.

    So clearing those keys does not return the node to a fresh-discovery
    state — it produces a state no real gateway is ever in: an auto-commissioned
    node with no coordinates. Downstream that is silent rather than loud: an
    asset tag anchors its position on the node's coordinates rather than on
    whether the node is commissioned, so a tag sighted at a node with no
    coordinates simply resolves to ``None``.

    Preserving them is safe because nothing else writes them. The dev
    ``mocknet_commission`` endpoint only stages the ``node.commissioned`` goal, and
    a test that places a node does so through the node's *reported* position, not
    through NV. Every other ``node`` key is a desired-property write and is
    dropped, which is what this reset exists to do.
    """
    raw = (nv_config or {}).get(NODE_SET)
    node_props = raw if isinstance(raw, dict) else {}
    placement = {k: node_props[k] for k in ("lat", "lon") if k in node_props}
    return {NODE_SET: placement} if placement else {}


@_routes.post("/reset-gateway-state", response_model=ApiResponse[MockNetGatewayStateResetResponse])
async def reset_gateway_state(
    mesh_service: Any = Depends(get_mesh_service),
    store: Store = Depends(get_store),
) -> ApiResponse[MockNetGatewayStateResetResponse]:
    """Clear the gateway's own twin state for mock nodes.

    Resetting a mock node resets the *simulated device*; it does not touch the
    gateway's model of that device. A desired property written by one test
    therefore survives into the next one — its sync state stays live in the
    ``PropertySyncManager`` and its target stays in the per-property sync
    table, from which the next restart restores it. Downstream, any UI
    that disables a control while a sync is in flight reads as permanently busy
    for reasons that have nothing to do with the test being run.

    Connectivity is the same problem in a slower disguise. A test that silences
    a node drives it OFFLINE, and an OFFLINE node is then skipped until
    ``offline_timeout`` (30 s) has elapsed — dozens of tests during which it is
    never contacted, so it cannot recover however healthy the mock now is, and
    every read of it returns whatever it last reported before going quiet. The
    backoff is dropped here so the next poll asks again; status still only
    returns to ONLINE when the node actually answers.

    The simulation's random sequence is the third carrier. Mock nodes jitter
    their readings to look like hardware, and a generator advances by however
    many draws the preceding tests happened to make — so a value read here
    depends on how many polls ran before, which depends on how fast the
    machine is. Restarting the sequence makes each file see the same draws.

    This clears all four so a test file starts from a gateway that has no
    opinion about what these devices should be doing:

    1. property sync states on every registered mesh node,
    2. the offline retry backoff on every node that is not answering,
    3. the simulation's random sequence, and
    4. ``nv_config`` on every ``node-*`` config — which is where a staged
       ``node.commissioned`` goal lives — except the node's auto-commissioned
       position, which is preserved (see ``_preserved_placement``).

    Deliberately **does not** touch scenarios. ``/reset`` restarts the default
    scenario, which is the wrong hammer for per-test isolation: a server booted
    with a non-default ``DEV_MOCKNET_DEFAULT_SCENARIO`` would be reset out from
    under the very suite that asked for it. Scenario identity is a property of
    the server, not of the test.
    """
    sync_states_cleared = mesh_service.clear_all_sync_states()
    mesh_service.clear_all_offline_backoff()
    reseed_simulation()

    configs_cleared = 0
    for config in get_all_configs(store):
        # Fleet-wide, to match the live clear above — and deliberately ahead of
        # the nv_config guard, because a device can hold a standing target
        # without holding a staged commissioning goal.
        _forget_sync_targets(store, config.node_id, "dev/reset_gateway_state")
        placement = _preserved_placement(config.nv_config)
        if (config.nv_config or {}) == placement:
            continue
        store.put(
            NodeConfig,
            config.node_id,
            replace(config, nv_config=placement),
            source="dev/reset_gateway_state",
        )
        configs_cleared += 1

    return envelope(
        MockNetGatewayStateResetResponse(
            sync_states_cleared=sync_states_cleared,
            configs_cleared=configs_cleared,
        )
    )


# ===========================================================================
# Node Endpoints
# ===========================================================================


@_routes.get("/nodes/{device_id}/received-writes", response_model=ApiResponse[MockNetReceivedWritesResponse])
async def get_node_received_writes(
    device_id: str,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetReceivedWritesResponse]:
    """Get a mock node's received-writes ledger.

    Every desired-property delivery the node observed over CoAP (oldest
    first, capped node-side). This is the observation channel for tests:
    it answers "did the gateway actually transmit this write?" without
    inferring it from twin state.
    """
    try:
        writes = manager.get_received_writes(device_id)
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return envelope(
        MockNetReceivedWritesResponse(
            device_id=device_id,
            writes=[
                MockNetReceivedWrite(
                    feature_set=w["feature_set"],
                    property=w["property"],
                    value=json_safe_value(w["value"]),
                    ts=w["ts"],
                )
                for w in writes
            ],
            total=len(writes),
        )
    )


@_routes.delete("/nodes/{device_id}/received-writes", response_model=ApiResponse[MockNetReceivedWritesClearResponse])
async def clear_node_received_writes(
    device_id: str,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetReceivedWritesClearResponse]:
    """Clear a mock node's received-writes ledger.

    Lets a test establish a clean observation window before driving a
    write, without resetting the node's twin state.
    """
    try:
        cleared = manager.clear_received_writes(device_id)
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return envelope(MockNetReceivedWritesClearResponse(device_id=device_id, cleared=cleared))


async def _run_node_command(
    manager: MockNetManager,
    mesh_service: Any,
    store: Store,
    device_id: str,
    command_name: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    """Execute a mock-node command and apply the reset-decommission side effect.

    Shared by ``/command`` and ``/command-and-wait``. Returns the manager's
    result dict. The ``reset`` verb returns the node itself to
    ``node.commissioned`` false; this drops the matching gateway-side goal and
    sync state so the next poll does not push the device straight back into
    service.
    """
    result = await manager.send_command(device_id, command_name, args)
    if command_name == "reset":
        config = get_config_by_device_id(store, device_id)
        staged = (config.nv_config or {}) if config is not None else {}
        node_props = staged.get(COMMISSIONED_FEATURE_SET) or {}
        if config is not None and COMMISSIONED_PROPERTY in node_props:
            nv_config = dict(config.nv_config or {})
            nv_config[COMMISSIONED_FEATURE_SET] = {
                name: value for name, value in node_props.items() if name != COMMISSIONED_PROPERTY
            }
            store.put(
                NodeConfig,
                config.node_id,
                replace(config, nv_config=nv_config),
                source="dev/reset_node",
            )
            mesh_service.clear_sync_states(config.device_id)
            _forget_sync_targets(store, config.node_id, "dev/reset_node")
    return result


@_routes.post("/nodes/{device_id}/command", response_model=ApiResponse[MockNetCommandResponse])
async def send_node_command(
    device_id: str,
    command: MockNetNodeCommandRequest,
    manager: MockNetManager = Depends(get_mocknet_manager),
    mesh_service: Any = Depends(get_mesh_service),
    store: Store = Depends(get_store),
) -> ApiResponse[MockNetCommandResponse]:
    """Send a command to a mock node.

    Available commands:
    - **set_online**: Set node online/offline status
      - args: `{"online": true/false}`
    - **set_property**: Override one reported property
      - args: `{"feature": "node", "prop": "uptime", "value": 5}`
    - **set_link_quality**: Slow this node's link or make it lossy
      - args: `{"delay_ms": 300}` or `{"delay_ms": [200, 800], "loss_rate": 0.05}`;
        `{}` restores a perfect link. Needs the in-memory mesh.
    - **reset**: Reset node to initial state, including ``node.commissioned``
      and a perfect link.
      Also drops the matching gateway-side goal on ``node-{device_id}`` so
      commissioned state from a prior test or session does not leak across
      resets. The scenario itself is left running.
      - args: `{}`

    The product's packs add verbs for their own node kinds; an unknown verb
    answers 400 with the verbs this product has.
    """
    try:
        result = await _run_node_command(manager, mesh_service, store, device_id, command.command, command.args)
        return envelope(
            MockNetCommandResponse(
                device_id=device_id,
                command=command.command,
                success=result.get("success", True),
                result=result,
                error=result.get("error"),
            )
        )
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@_routes.post("/fleet/command", response_model=ApiResponse[MockNetFleetCommandResponse])
async def send_fleet_command(
    command: MockNetFleetCommandRequest,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetFleetCommandResponse]:
    """Send a fleet-wide control command to every mock node at once.

    Available commands:
    - **fleet_offline**: set every registered node offline (drives the
      fleet-timeout path). Optional ``args.auto_restore_after_seconds`` (number)
      schedules a deferred ``fleet_online`` so a single call reproduces the
      dark-then-recover cycle. Latest-call-wins: a newer fleet command cancels
      any pending auto-restore.
    - **fleet_online**: bring every registered node back online (also cancels
      any pending auto-restore).
    - **fleet_link_quality**: give every node the same link. ``args.delay_ms``
      is a number or ``[min, max]`` in milliseconds, drawn per request;
      ``args.loss_rate`` (0 to 1) loses that share of responses after the node
      has acted. No args restores a perfect mesh. Polls run a bounded number
      at a time, so a per-request delay stretches the whole poll sweep the way
      a real site's mesh does. Needs the in-memory mesh (the mock mesh
      ``src/cli/serve/run.py`` serves).

    Empty fleets are a no-op (``affected: 0``), never an error.
    """
    try:
        result = await manager.send_fleet_command(command.command, command.args)
        return envelope(
            MockNetFleetCommandResponse(
                success=result.get("success", True),
                command=result.get("command", command.command),
                affected=result.get("affected", 0),
                auto_restore_after_seconds=result.get("auto_restore_after_seconds"),
                delay_ms=result.get("delay_ms"),
                loss_rate=result.get("loss_rate"),
                error=result.get("error"),
            )
        )
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@_routes.post("/nodes/{device_id}/commission", response_model=ApiResponse[MockNetCommissionResponse])
async def mocknet_commission(
    device_id: str,
    body: MockNetCommissionRequest,
    store: Store = Depends(get_store),
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[MockNetCommissionResponse]:
    """Commission a mock node at a position by writing both to the device.

    Looks up the NodeConfig by the mock node's device ID and writes
    ``node.commissioned`` together with ``node.lat``/``node.lon``. Intended
    for e2e test setup — skips the full commissioning flow, which is why it
    does not go through `set_commissioned` and leaves no audit row.

    It writes the *device* rather than the record because that is where the
    answer comes from: a fixture that flipped the record would stage a world
    every projection reports as uncommissioned. Mock nodes accept and echo the
    properties like real firmware (`simulation/mock/core/base_node.py`), so the
    commissioned flag arrives on the next poll. The position reads from the
    write's target at once, the way an operator's placement does.

    The position is part of commissioning a device, and the e2e tests stage
    asset-tag anchors at known coordinates through this route. Dropping it
    left each node where auto-commission had put it, beside the site.

    The position goes with it, as a desired write in the same batch. Poking the
    simulated device's own lat/lon instead does not hold: auto-commission
    allocates a position at registration and pushes it, and an RW_NV desired
    value rides every poll until the device echoes it. So a fixture that only
    set the device reverted to the allocated position on the next poll, and the
    test that noticed was the one that polled before asserting.

    Returns 404 if no NodeConfig exists for the given device_id.
    """
    config = get_config_by_device_id(store, device_id)
    if config is None:
        raise HTTPException(
            status_code=404,
            detail={"status": "error", "message": f"no node found for device {device_id!r}"},
        )
    properties = {
        # Both live in `node`: one feature set, one write.
        COMMISSIONED_FEATURE_SET: {
            COMMISSIONED_PROPERTY: True,
            # Decimicrodegrees (degrees x 1e7), the device's own unit.
            "lat": round(body.lat * _DECIMICRODEGREES_PER_DEGREE),
            "lon": round(body.lng * _DECIMICRODEGREES_PER_DEGREE),
        },
    }
    set_device_properties(
        store,
        mesh_service,
        config.node_id,
        properties,
        source=(SourceKind.SYSTEM, SourceSubsystem.DEV_FIXTURE),
        source_actor="dev/mocknet_commission",
    )
    return envelope(MockNetCommissionResponse(status="ok"))


# ===========================================================================
# Scenario Endpoints
# ===========================================================================


@_routes.get("/scenarios", response_model=ApiResponse[MockNetScenarioListResponse])
async def list_scenarios(
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetScenarioListResponse]:
    """List available scenarios.

    Returns all builtin and custom scenarios with their metadata.
    The `active` field indicates which scenario is currently running.
    """
    try:
        items = manager.list_scenarios()
        return envelope(
            MockNetScenarioListResponse(
                scenarios=[MockNetScenarioInfo(**s) for s in items],
            )
        )
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e


@_routes.post("/scenarios/{name}/start", response_model=ApiResponse[MockNetStartScenarioResponse])
async def start_scenario(
    name: str,
    manager: MockNetManager = Depends(get_mocknet_manager),
    store: Store = Depends(get_store),
    mesh_service: Any = Depends(get_mesh_service),
) -> ApiResponse[MockNetStartScenarioResponse]:
    """Start a scenario by name.

    Stops any currently running scenario and starts the specified one.

    If the scenario sets ``commission_observers: true`` (see
    ``ScenarioConfig`` in ``simulation/mock/scenarios/schema.py``), every
    node listed as a key in ``initial_observations`` is auto-commissioned
    after the scenario starts so the asset-tag layer on the site map has
    anchor positions to project against. Demo scenarios opt in; an e2e
    scenario that leaves it off (``demo_default``) lets e2e tests stage
    commissioning explicitly.
    """
    try:
        status = await manager.start_scenario(name)
        scenario = ScenarioLoader().load_scenario(name)
        if scenario.commission_observers and scenario.initial_observations:
            flipped = await _commission_scenario_observers(
                store,
                mesh_service,
                list(scenario.initial_observations.keys()),
            )
            if flipped:
                log.info(
                    "Auto-commissioned %d observer(s) for scenario %r: %s",
                    len(flipped),
                    name,
                    flipped,
                )
        return envelope(
            MockNetStartScenarioResponse(
                success=True,
                scenario=name,
                node_count=status.get("node_count", 0),
                error=None,
            )
        )
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=f"Scenario '{name}' not found") from e


@_routes.post("/scenarios/{name}/stop", response_model=ApiResponse[MockNetStartScenarioResponse])
async def stop_scenario(
    name: str,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetStartScenarioResponse]:
    """Stop the current scenario.

    The `name` parameter must match the currently running scenario.
    """
    try:
        status = await manager.stop()
        return envelope(
            MockNetStartScenarioResponse(
                success=True,
                scenario=name,
                node_count=status.get("node_count", 0),
                error=None,
            )
        )
    except RuntimeError as e:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-unavailable",
        ) from e


# ===========================================================================
# Toggle Endpoints (in-process MockNetwork)
# ===========================================================================


@_routes.post("/toggle", response_model=ApiResponse[MockNetToggleResponse])
async def toggle_mocknet(
    body: MockNetToggleRequest,
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetToggleResponse]:
    """Toggle the in-process mock network on or off.

    When enabled, starts the MockNetwork with the default YAML scenario
    using real CoAP/UDP sockets. Mock nodes appear as real devices on
    the loopback network.

    When disabled, stops all mock nodes and shuts down the control plane.
    """
    try:
        if body.enabled:
            if manager.is_running:
                status = manager.get_status()
            else:
                status = await manager.start()
        else:
            status = await manager.stop()

        return envelope(MockNetToggleResponse(**status))
    except RuntimeError as e:
        raise ApiError(
            status=409,
            title="Conflict",
            detail=str(e),
            type_uri="urn:problem-type:mocknet-conflict",
        ) from e
    except Exception as e:
        log.exception("MockNet toggle failed")
        raise ApiError(
            status=500,
            title="Internal Server Error",
            detail=f"Failed to toggle mock network: {e}",
            type_uri="urn:problem-type:mocknet-error",
        ) from e


@_routes.get("/toggle", response_model=ApiResponse[MockNetToggleResponse])
async def get_mocknet_toggle_status(
    manager: MockNetManager = Depends(get_mocknet_manager),
) -> ApiResponse[MockNetToggleResponse]:
    """Get the current mock network toggle state."""
    status = manager.get_status()
    return envelope(MockNetToggleResponse(**status))


def _with_summary(container: type[CamelModel], name: str, annotation: Any) -> type[CamelModel]:
    """``container`` with its field ``name`` holding a product's node summary.

    The model keeps the container's name, docstring and the field's
    description, so the OpenAPI document names the components it always has.
    """
    original = container.model_fields[name]
    # create_model's overloads cannot type a field set built at run time.
    make_model: Any = create_model
    return cast(
        "type[CamelModel]",
        make_model(
            container.__name__,
            __base__=container,
            __doc__=container.__doc__,
            **{name: (annotation, Field(original.default, description=original.description))},
        ),
    )


def build_mocknet_router(packs: Iterable[Any] = ()) -> APIRouter:
    """The MockNet routes, with the node summary the product's packs give (``mocknet_node``).

    The list, node and command-and-wait routes answer with the composed
    summary; every other route is the same for every product.
    """
    summary = composed_response_model(packs, "mocknet_node", MockNetNodeSummary)
    if summary is MockNetNodeSummary:
        list_response: type[CamelModel] = MockNetNodeListResponse
        wait_response: type[CamelModel] = MockNetCommandAndWaitResponse
    else:
        list_response = _with_summary(MockNetNodeListResponse, "nodes", cast("Any", list)[summary])
        wait_response = _with_summary(MockNetCommandAndWaitResponse, "node", summary)

    # Mock-network surface: owner-only, reads included (it is a developer surface).
    router = APIRouter(prefix="/mocknet", tags=["MockNet"], dependencies=[min_role(Role.OWNER)])
    router.include_router(_routes)

    @router.get("/nodes", response_model=ApiResponse[list_response])  # type: ignore[valid-type]
    async def list_nodes(
        limit: int = Query(50, ge=1, le=200, description="Maximum nodes to return"),
        cursor: str | None = Query(None, description="Pagination cursor"),
        manager: MockNetManager = Depends(get_mocknet_manager),
    ) -> ApiResponse[Any]:
        """List mock nodes with pagination.

        Returns a paginated list of all nodes in the current scenario.
        Use the `next_cursor` value to fetch the next page.
        """
        try:
            data = manager.list_nodes(limit=limit, cursor=cursor)
            return envelope(list_response(**data))
        except RuntimeError as e:
            raise ApiError(
                status=503,
                title="Service Unavailable",
                detail=str(e),
                type_uri="urn:problem-type:mocknet-unavailable",
            ) from e

    @router.get("/nodes/{device_id}", response_model=ApiResponse[summary])  # type: ignore[valid-type]
    async def get_node(
        device_id: str,
        manager: MockNetManager = Depends(get_mocknet_manager),
    ) -> ApiResponse[Any]:
        """Get a specific mock node by ID.

        Returns detailed information about a single node including:
        - Online status
        - Lamp status
        - Alarm state
        - Firmware versions
        - The readings its node kind adds
        """
        try:
            data = manager.get_node_info(device_id)
            return envelope(summary(**data))
        except RuntimeError as e:
            raise ApiError(
                status=503,
                title="Service Unavailable",
                detail=str(e),
                type_uri="urn:problem-type:mocknet-unavailable",
            ) from e
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    @router.post("/nodes/{device_id}/command-and-wait", response_model=ApiResponse[wait_response])  # type: ignore[valid-type]
    async def send_node_command_and_wait(
        device_id: str,
        command: MockNetNodeCommandRequest,
        manager: MockNetManager = Depends(get_mocknet_manager),
        mesh_service: Any = Depends(get_mesh_service),
        store: Store = Depends(get_store),
        polls: int = Query(1, ge=1, le=10, description="Mesh poll cycles to drive before reading settled state"),
    ) -> ApiResponse[Any]:
        """Issue a node command, drive mesh poll(s), then return the settled node state.

        Removes the manual drive → poll → read chain: a command's effect only reaches
        the twin after a mesh poll, so this sends the command, runs ``polls`` poll
        cycles, and returns the resulting ``MockNetNodeSummary`` in one call. Some
        transitions need ``polls > 1`` (e.g. a node is considered offline only after
        roughly three failed polls).
        """
        try:
            result = await _run_node_command(manager, mesh_service, store, device_id, command.command, command.args)
            polled = 0
            for _ in range(polls):
                await mesh_service.poll_once()
                polled += 1
            data = manager.get_node_info(device_id)
            return envelope(
                wait_response(
                    device_id=device_id,
                    command=command.command,
                    success=result.get("success", True),
                    result=result,
                    error=result.get("error"),
                    polled=polled,
                    node=summary(**data),
                )
            )
        except RuntimeError as e:
            raise ApiError(
                status=503,
                title="Service Unavailable",
                detail=str(e),
                type_uri="urn:problem-type:mocknet-unavailable",
            ) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    return router


#: The routes of a product whose packs extend no node summary.
router = build_mocknet_router()
