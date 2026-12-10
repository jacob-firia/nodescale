# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Stage the three unconverged sync shapes on demand (dev/test only).

Every downstream consumer of the pending model needs the same three nodes in
front of it: one write still settling, one that has been settling too long, and
one parked because the device is unreachable. Producing them by hand takes a
mock fault, a write, a wait proportional to the poll interval, and a device that
must not converge in the meantime — which is slow, order-dependent, and easy to
get subtly wrong in a way that makes a passing test meaningless.

So this router stages all three in one call and reports the settled judged block
back, and everything that needs the state — the Playwright scripts, the e2e
tests, a person clicking through the UI — reuses it rather than re-deriving it.
It is built to be checked: the observable is deterministic (STUCK is
reached by backdating the episode, not by waiting), driving and observing are
separate verbs, and ``/clear`` returns the fleet to where it started.

Backdating is the one liberty taken. STUCK is "pending for longer than two poll
intervals", and the honest way to reach it is to wait that long — 10s at the
default cadence, minutes on a slow one. Moving the episode's start instead
produces exactly the state the read surfaces judge, because they judge from
``queued_at`` and nothing else.

Requires the mock network: the pending and stuck shapes need a device that ACKs
and then ignores, which no real device can be asked to do.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies import (
    get_commands_manager,
    get_mesh_service,
    get_mocknet_manager,
    get_node_registry,
)
from src.core.auth.roles import Role
from src.core.devices.records import NodeConfig
from src.core.devices.schemas.sync_divergence import (
    SeededDivergence,
    SeededDivergenceNode,
    SeedSyncDivergenceRequest,
)
from src.core.devices.use_cases.commands.set_device_properties import set_single_property
from src.core.devices.use_cases.queries.device_resolver import resolve_device
from src.core.devices.use_cases.queries.get_property_sync_status import build_property_sync_status
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.core.shared.clock import epoch
from src.infrastructure.errors import ApiError
from src.infrastructure.response.envelope import ApiResponse, envelope
from src.infrastructure.store import get_store

if TYPE_CHECKING:
    from src.infrastructure.store.store import Store

log = logging.getLogger(__name__)

# Dev surface: owner-only, like every dev and mock-network route.
router = APIRouter(prefix="/sync", tags=["Development"], dependencies=[min_role(Role.OWNER)])

# Persistent (RW_NV), because only a persistent write stays pending — a volatile
# one settles on the ACK and can never be stuck. This property because it is in
# the core's pwr feature, which every node template carries: a property of one node kind would
# restrict the fixture to scenarios with at least three nodes of that kind.
_FS = "pwr"
_PROP = "htrTgtC"

# The three shapes, in the order they are assigned to the nodes found.
_SHAPES = ("pending", "stuck", "offline_queued")

# How many advertise+poll rounds the teardown will spend waiting for a node it
# took offline to register again. Bounded rather than unbounded: a fixture that
# hangs is worse than one that reports an unconverged node, and the response
# shows the judged block either way.
_RESTORE_ROUNDS = 5

# How many polls the seed will spend getting the gateway to agree that the node
# it silenced is gone. Silencing the device is not the same fact as the gateway
# having noticed: connectivity needs DEFAULT_MAX_FAILED_POLLS (3) consecutive
# failures before it declares OFFLINE, and until it does, a write to that node
# is an ordinary pending write rather than a parked one. Five leaves slack over
# the three.
_SILENCE_ROUNDS = 5


def _reported(registry: Any, device_id: str) -> Any:
    """What the device last said about the seeded property, or None."""
    node = registry.get(device_id)
    if node is None:
        return None
    return node.get_all_feature_data().get(_FS, {}).get(_PROP)


def _online(registry: Any, device_id: str) -> bool:
    node = registry.get(device_id)
    return node is not None and getattr(node.connectivity, "status", None) == "online"


def _candidates(store: Store, registry: Any) -> list[NodeConfig]:
    """Nodes whose device actually reports the seeded property, in ID order.

    Filtering on the report rather than on commissioning is the difference
    between a fixture and a shape that merely looks like one. A fleet's first
    three nodes need not all report it, and one that does not seeds a write with
    ``reported`` and ``undoValue`` null — pending in the status field but
    carrying none of the state the surfaces under test are supposed to show.
    """
    configs = [c for c in store.get_all(NodeConfig) if c.device_id]
    with_prop = [c for c in configs if _reported(registry, c.device_id) is not None]
    return sorted(with_prop, key=lambda c: c.node_id)


def _divergent_value(current: Any, preferred: float) -> float:
    """A value the device is not already running.

    Writing what a node already reports converges on the ACK and stages
    nothing, and a previous seed's teardown can leave the fleet at exactly the
    value the next seed asks for. Stepping off the current value makes the seed
    idempotent — call it any number of times and it stages a real divergence
    every time.
    """
    try:
        if float(current) == float(preferred):
            return preferred + 1
    except (TypeError, ValueError):
        pass
    return preferred


async def _mock(manager: Any, device_id: str, command: str, **args: Any) -> None:
    await manager.send_command(device_id, command, args)


def _judged(store: Store, registry: Any, commands: Any, node_id: str, poll_interval_sec: float) -> Any:
    """Read the seeded property back through the device page's own query.

    Deliberately not a hand-built summary of what the seed just did: a fixture
    that reports its own intent cannot tell a caller that it failed to land.
    """
    resolved = resolve_device(node_id, store, node_registry=registry, commands_manager=commands)
    if resolved is None:
        return None
    status = build_property_sync_status(node_id, resolved, poll_interval_sec=poll_interval_sec)
    return status.properties.get(_FS, {}).get(_PROP)


@router.post("/seed-divergence", response_model=ApiResponse[SeededDivergence])
async def seed_sync_divergence(
    body: SeedSyncDivergenceRequest | None = None,
    store: Store = Depends(get_store),
    mesh_service: Any = Depends(get_mesh_service),
    mocknet: Any = Depends(get_mocknet_manager),
    registry: Any = Depends(get_node_registry),
    commands: Any = Depends(get_commands_manager),
) -> ApiResponse[SeededDivergence]:
    """Stage one pending, one stuck, and one queued-offline property.

    Without ``nodeIds``, takes the first three nodes reporting the
    property, in ID order. That is stable on a warm fleet but not across a cold
    start — a node that has not answered a poll yet is not a candidate, so the
    same request a few seconds apart can pick different nodes. A caller that
    will assert against a named node should pass ``nodeIds`` and get exactly
    those, in the order given.

    Fewer than three usable nodes is a 409 rather than a partial seed: a
    caller that asked for the divergence set and silently got two thirds of it
    would assert against the third and read the absence as a product bug.

    Returns the judged block for each node as the gateway now reports it —
    the same field the UI reads — so a caller verifies the fixture landed
    instead of assuming it.
    """
    body = body or SeedSyncDivergenceRequest()
    if body.node_ids:
        configs = [store.get(NodeConfig, wp) for wp in body.node_ids]
        missing = [wp for wp, c in zip(body.node_ids, configs, strict=True) if c is None]
        if missing:
            raise ApiError(
                status=404,
                title="Not Found",
                detail=f"not nodes on this gateway: {', '.join(missing)}",
                type_uri="urn:problem-type:node-not-found",
            )
        chosen = [c for c in configs if c is not None]
    else:
        chosen = _candidates(store, registry)

    if len(chosen) < len(_SHAPES):
        raise ApiError(
            status=409,
            title="Conflict",
            detail=(
                f"need {len(_SHAPES)} nodes reporting {_FS}.{_PROP} to seed the divergence set, found {len(chosen)}"
            ),
            type_uri="urn:problem-type:insufficient-fleet",
        )

    poll_interval_sec = mesh_service.poll_interval_sec()
    assigned = dict(zip(_SHAPES, chosen[: len(_SHAPES)], strict=True))

    # Drive first, all of it, before any write: a node that is still accepting
    # writes when its write arrives converges on the next poll and the shape is
    # gone before it is observed.
    for shape in ("pending", "stuck"):
        await _mock(mocknet, assigned[shape].device_id, "drop_writes", feature=_FS, prop=_PROP)

    # Silence the device, then poll until the gateway agrees it is gone. Polling
    # once is not enough and the difference is the whole shape: connectivity
    # declares OFFLINE only after three consecutive failures, and a write placed
    # before that lands as an ordinary pending write on a device that happens not
    # to answer — which is precisely the state "queued — offline" exists to be
    # distinguished from. The loop is what makes the fixture order-independent;
    # without it the shape came out right only on a fleet some earlier call had
    # already knocked offline.
    offline_id = assigned["offline_queued"].device_id
    await _mock(mocknet, offline_id, "set_online", online=False)
    for _ in range(_SILENCE_ROUNDS):
        await mesh_service.poll_once()
        if not _online(registry, offline_id):
            break

    for config in assigned.values():
        value = _divergent_value(_reported(registry, config.device_id), body.value)
        set_single_property(
            store,
            mesh_service,
            config.node_id,
            _FS,
            _PROP,
            value,
            source=(SourceKind.OPERATOR, SourceSubsystem.DEV_FIXTURE),
        )

    # Age the stuck node's episode past the threshold rather than waiting it
    # out. The read surfaces derive the age from queued_at, so this produces
    # the state they judge, not an approximation of it.
    stuck_state = commands.get_or_create(assigned["stuck"].device_id).get_property_sync_state(_FS, _PROP)
    if stuck_state is not None and stuck_state.queued_at is not None:
        stuck_state.queued_at = epoch() - (body.stuck_poll_intervals * poll_interval_sec)

    await mesh_service.poll_once()

    nodes = [
        SeededDivergenceNode(
            shape=shape,
            node_id=config.node_id,
            device_id=config.device_id,
            feature_set=_FS,
            property_name=_PROP,
            sync=_judged(store, registry, commands, config.node_id, poll_interval_sec),
        )
        for shape, config in assigned.items()
    ]
    log.info("Seeded sync divergence on %s", [n.node_id for n in nodes])
    return envelope(SeededDivergence(nodes=nodes, poll_interval_sec=poll_interval_sec))


@router.post("/clear-divergence", response_model=ApiResponse[SeededDivergence])
async def clear_sync_divergence(
    store: Store = Depends(get_store),
    mesh_service: Any = Depends(get_mesh_service),
    mocknet: Any = Depends(get_mocknet_manager),
    registry: Any = Depends(get_node_registry),
    commands: Any = Depends(get_commands_manager),
) -> ApiResponse[SeededDivergence]:
    """Let the seeded properties converge, and report where they landed.

    Releases the write freeze and brings the offline node back, then polls twice
    — once for the devices to apply the writes they had been ignoring, once for
    the gateway to see the echo. Convergence is left to the ordinary path rather
    than reached by clearing the sync table directly, so the fixture's teardown
    exercises the same code its setup was staging against.

    Sweeps every commissioned node rather than the three the seed picked.
    Releasing a node that was never frozen and onlining one that never went
    offline are both no-ops, and the alternative — recomputing the seed's
    selection — cannot find the offline node, which by then reports nothing and
    so is not a candidate. Clearing has to work without knowing what was staged.

    **A node the gateway has already declared offline does not come back inside
    this call.** The device is put back immediately, but the gateway only
    re-polls a node it has given up on when its offline-retry sweep comes round
    (``MESH_OFFLINE_TIMEOUT``, 180s by default), and nothing here can shorten
    that without reaching past the mesh layer this fixture exists to exercise.
    It does converge on its own; the response reports each node's actual judged
    block, so a caller can see that one is still offline rather than assume the
    teardown finished. A caller that must have a clean fleet immediately should
    re-seed with explicit ``nodeIds`` rather than wait.
    """
    poll_interval_sec = mesh_service.poll_interval_sec()
    fleet = [c for c in store.get_all(NodeConfig) if c.device_id]

    for config in fleet:
        await _mock(mocknet, config.device_id, "restore_writes", feature=_FS, prop=_PROP)
        await _mock(mocknet, config.device_id, "set_online", online=True)

    # Advertise, not just poll. Coming back online is not enough on its own: the
    # gateway polls the nodes it holds registrations for, and a node that went
    # offline has to hear an advertisement and register again before it is in
    # that set. This recovers a node that has stopped answering but has not yet
    # been declared offline; one the gateway has already given up on waits for
    # the offline-retry sweep (MESH_OFFLINE_TIMEOUT) and cannot be hurried from
    # here. See the docstring — the response reports where each node actually
    # landed, so an unconverged one is visible rather than assumed away.
    for _ in range(_RESTORE_ROUNDS):
        await mesh_service.advertise_once()
        await mesh_service.poll_once()
        if all(_online(registry, c.device_id) for c in fleet):
            break
    # One more, for the echo: the round above proves the devices are answering,
    # not that the gateway has seen them apply the writes it had been re-sending.
    await mesh_service.poll_once()

    # Reported only now that the fleet is answering again — the offline node is
    # a candidate at this point and was not before.
    nodes = [
        SeededDivergenceNode(
            shape=shape,
            node_id=config.node_id,
            device_id=config.device_id,
            feature_set=_FS,
            property_name=_PROP,
            sync=_judged(store, registry, commands, config.node_id, poll_interval_sec),
        )
        for shape, config in zip(_SHAPES, _candidates(store, registry), strict=False)
    ]
    return envelope(SeededDivergence(nodes=nodes, poll_interval_sec=poll_interval_sec))
