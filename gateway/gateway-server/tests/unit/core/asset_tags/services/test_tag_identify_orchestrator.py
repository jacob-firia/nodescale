# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for TagIdentifyOrchestrator.

The orchestrator's job: given the in-memory AssetTagRegistry, decide which
node owns each tag (closest by RSSI with hysteresis + staleness +
floor), then write ``node.do_id`` via ``identify_device`` so the LED
follows the tag. Refcount semantics keep the LED on while ≥1 tag is
assigned to a node.

Tests use a hand-built ``AssetTagRegistry`` (the same object the production
handler calls ``ingest`` on) and a mocked ``mesh_service``. Time is fed
through a manually-controlled ``FakeClock`` so debounce / staleness windows
are deterministic.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from src.core.asset_tags.use_cases.asset_tag import AssetTagRegistry
from src.core.asset_tags.use_cases.services.tag_identify_orchestrator import (
    TagIdentifyConfig,
    TagIdentifyOrchestrator,
)
from src.core.devices.records import NodeConfig
from src.infrastructure.store.store import Store
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


# ── Fixtures ────────────────────────────────────────────────────────


class FakeClock:
    """Deterministic clock for orchestrator tests.

    The orchestrator takes ``clock: Callable[[], datetime]`` so tests can
    advance time explicitly through staleness and debounce windows without
    relying on real wall-clock progression.
    """

    def __init__(self, start: datetime) -> None:
        self._t = start

    def __call__(self) -> datetime:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t = self._t + timedelta(seconds=seconds)


# Two nodes `NODE_A` and `NODE_B`; their mesh-MAC device_ids and human node_ids:
WP1_DEVICE = "AA:11:11:11:11:11"
WP1_ID = "node-1"
WP2_DEVICE = "BB:22:22:22:22:22"
WP2_ID = "node-2"

# Two tags
TAG_A_MAC = 0xA1A1A1A1A1A1
TAG_B_MAC = 0xB2B2B2B2B2B2

# Reproducible test epoch
_T0 = datetime.fromtimestamp(1_000.0, tz=UTC)


def _make_store() -> Store:
    """Store pre-populated with NodeConfig for `NODE_A` and `NODE_B`."""
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        WP1_ID,
        NodeConfig(node_id=WP1_ID, device_id=WP1_DEVICE, name="Node One"),
    )
    store.put(
        NodeConfig,
        WP2_ID,
        NodeConfig(node_id=WP2_ID, device_id=WP2_DEVICE, name="Node Two"),
    )
    return store


def _make_mesh() -> MagicMock:
    """Mock MeshService that accepts identify writes (online + sync OK)."""
    mesh = MagicMock()
    online = MagicMock()
    online.status = ConnectionStatus.ONLINE
    mesh.get_node.return_value = online
    mesh.set_desired_property.return_value = {"sync_status": "pending"}
    return mesh


def _ingest(
    registry: AssetTagRegistry,
    *,
    device_id: str,
    mac: int,
    rssi: float,
    when: datetime,
) -> None:
    """Helper that drives a single (mac, rssi) sighting from one node
    into the registry, matching the wire-shape of a TAGCTL payload."""
    registry.ingest(
        device_id,
        {
            "tag_count": 1,
            "tag_mac": [mac],
            "tag_rssi": [rssi],
        },
        when,
    )


def _ingest_many(
    registry: AssetTagRegistry,
    *,
    device_id: str,
    sightings: list[tuple[int, float]],
    when: datetime,
) -> None:
    """Drive a multi-tag sighting from one node in a single TAGCTL payload.

    The registry's prune step keys off the report's admitted set: any tag the
    registry has previously seen *from this device_id* but is *not* in this
    report drops that node's observation. Multi-tag scenarios must
    therefore submit all tags one node sees in a single ``ingest`` call,
    or earlier observations get pruned mid-test.
    """
    registry.ingest(
        device_id,
        {
            "tag_count": len(sightings),
            "tag_mac": [mac for mac, _ in sightings],
            "tag_rssi": [rssi for _, rssi in sightings],
        },
        when,
    )


def _build(
    *,
    enabled: bool = True,
    rssi_floor_dbm: int = -85,
    hysteresis_dbm: int = 5,
    stale_obs_sec: int = 30,
    debounce_sec: int = 5,
    clock: FakeClock | None = None,
) -> tuple[TagIdentifyOrchestrator, AssetTagRegistry, Store, MagicMock, FakeClock]:
    """Construct an orchestrator with backing registry, store, mesh, clock."""
    if clock is None:
        clock = FakeClock(_T0)
    registry = AssetTagRegistry()
    store = _make_store()
    mesh = _make_mesh()
    orch = TagIdentifyOrchestrator(
        config=TagIdentifyConfig(
            enabled=enabled,
            rssi_floor_dbm=rssi_floor_dbm,
            hysteresis_dbm=hysteresis_dbm,
            stale_obs_sec=stale_obs_sec,
            debounce_sec=debounce_sec,
        ),
        registry=registry,
        store=store,
        mesh_service=mesh,
        clock=clock,
    )
    return orch, registry, store, mesh, clock


def _identify_calls(mesh: MagicMock) -> list[tuple[str, bool]]:
    """Return list of (device_id, active) tuples observed on set_desired_property."""
    out: list[tuple[str, bool]] = []
    for call in mesh.set_desired_property.call_args_list:
        device_id, feature_set, prop_name, value = call.args
        if feature_set == NODE_SET and prop_name == "do_id":
            out.append((device_id, value))
    return out


# ── Disabled gate ───────────────────────────────────────────────────


def test_disabled_orchestrator_writes_nothing() -> None:
    """When TAG_LED_ENABLE=false, reconcile() is a no-op even with sightings."""
    orch, registry, _store, mesh, clock = _build(enabled=False)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert mesh.set_desired_property.call_args_list == []
    assert orch.assignments() == {}


# ── Single-tag basics ───────────────────────────────────────────────


def test_single_tag_assigns_closest_node() -> None:
    """Tag seen by two nodes assigns to the one with stronger RSSI."""
    orch, registry, _store, mesh, clock = _build()
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())

    orch.reconcile()

    assert orch.assignments() == {TAG_A_MAC: WP1_DEVICE}
    assert orch.refcount(WP1_DEVICE) == 1
    assert orch.refcount(WP2_DEVICE) == 0
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]


def test_single_tag_disappearing_turns_led_off() -> None:
    """When all observations age out, the node's LED turns off."""
    orch, registry, _store, mesh, clock = _build(stale_obs_sec=30)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]

    # Advance past the staleness window — the existing observation is now
    # too old to count, debounce window also elapses.
    clock.advance(60)
    orch.reconcile()

    assert orch.assignments() == {}
    assert _identify_calls(mesh) == [(WP1_DEVICE, True), (WP1_DEVICE, False)]


# ── Reassignment scenarios ──────────────────────


def test_user_scenario_two_tags_share_then_split_then_rejoin() -> None:
    """Walk this sequence.

    Step 1: tagA and tagB both closest to `NODE_A`     → `NODE_A` on, `NODE_B` off
    Step 2: tagA drifts so `NODE_B` becomes closest    → `NODE_A` stays on (still owns
                                                    tagB), `NODE_B` turns on
    Step 3: tagA returns to `NODE_A`                   → `NODE_A` still on, `NODE_B` turns off
    Step 4: both tags vanish entirely             → `NODE_A` turns off
    """
    orch, registry, _store, mesh, clock = _build(debounce_sec=0)

    # Step 1 — `NODE_A` sees both tags (strong); `NODE_B` only sees TAG_A (weak).
    _ingest_many(
        registry,
        device_id=WP1_DEVICE,
        sightings=[(TAG_A_MAC, -55.0), (TAG_B_MAC, -50.0)],
        when=clock(),
    )
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())
    orch.reconcile()
    assert orch.assignments() == {TAG_A_MAC: WP1_DEVICE, TAG_B_MAC: WP1_DEVICE}
    assert orch.refcount(WP1_DEVICE) == 2
    assert orch.refcount(WP2_DEVICE) == 0
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]

    # Step 2 — `NODE_A` still sees both tags but TAG_A weakened; `NODE_B` now strongest for TAG_A.
    clock.advance(1)
    _ingest_many(
        registry,
        device_id=WP1_DEVICE,
        sightings=[(TAG_A_MAC, -75.0), (TAG_B_MAC, -50.0)],
        when=clock(),
    )
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert orch.assignments()[TAG_A_MAC] == WP2_DEVICE
    assert orch.assignments()[TAG_B_MAC] == WP1_DEVICE
    assert orch.refcount(WP1_DEVICE) == 1  # still owns TAG_B
    assert orch.refcount(WP2_DEVICE) == 1
    # `NODE_A` should NOT have toggled off — it still owns TAG_B. `NODE_B` turned on.
    assert _identify_calls(mesh) == [
        (WP1_DEVICE, True),
        (WP2_DEVICE, True),
    ]

    # Step 3 — TAG_A returns to `NODE_A` (clear hysteresis the other direction).
    clock.advance(1)
    _ingest_many(
        registry,
        device_id=WP1_DEVICE,
        sightings=[(TAG_A_MAC, -55.0), (TAG_B_MAC, -50.0)],
        when=clock(),
    )
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())
    orch.reconcile()
    assert orch.assignments()[TAG_A_MAC] == WP1_DEVICE
    assert orch.refcount(WP1_DEVICE) == 2
    assert orch.refcount(WP2_DEVICE) == 0
    # `NODE_B` should turn OFF (lost its only tag); `NODE_A` already on, so no extra write for it.
    assert _identify_calls(mesh) == [
        (WP1_DEVICE, True),
        (WP2_DEVICE, True),
        (WP2_DEVICE, False),
    ]

    # Step 4 — tags vanish from everyone (advance past staleness).
    clock.advance(60)
    orch.reconcile()
    assert orch.assignments() == {}
    assert _identify_calls(mesh) == [
        (WP1_DEVICE, True),
        (WP2_DEVICE, True),
        (WP2_DEVICE, False),
        (WP1_DEVICE, False),
    ]


# ── Hysteresis ──────────────────────────────────────────────────────


def test_hysteresis_holds_assignment_when_competitor_is_close() -> None:
    """A 3 dB lead with 5 dB hysteresis must NOT cause reassignment."""
    orch, registry, _store, mesh, clock = _build(hysteresis_dbm=5)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())
    orch.reconcile()  # `NODE_A` takes ownership
    assert orch.assignments()[TAG_A_MAC] == WP1_DEVICE

    # `NODE_B` now leads by 3 dB — below hysteresis, `NODE_A` retains.
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-60.0, when=clock())
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-57.0, when=clock())
    orch.reconcile()
    assert orch.assignments()[TAG_A_MAC] == WP1_DEVICE
    # Only the initial `NODE_A`-on write occurred.
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]


def test_hysteresis_releases_when_competitor_clears_threshold() -> None:
    """A lead exactly equal to hysteresis triggers reassignment."""
    orch, registry, _store, mesh, clock = _build(hysteresis_dbm=5, debounce_sec=0)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())
    orch.reconcile()

    clock.advance(1)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-65.0, when=clock())
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-60.0, when=clock())  # 5 dB lead
    orch.reconcile()
    assert orch.assignments()[TAG_A_MAC] == WP2_DEVICE
    assert _identify_calls(mesh) == [
        (WP1_DEVICE, True),
        (WP2_DEVICE, True),
        (WP1_DEVICE, False),
    ]


# ── RSSI floor ──────────────────────────────────────────────────────


def test_rssi_floor_drops_weak_observations() -> None:
    """A tag visible only at -90 dBm with floor at -85 has no closest node."""
    orch, registry, _store, mesh, _ = _build(rssi_floor_dbm=-85)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-90.0, when=_T0)
    orch.reconcile()
    assert orch.assignments() == {}
    assert mesh.set_desired_property.call_args_list == []


def test_rssi_floor_picks_strongest_above_floor() -> None:
    """Below-floor candidates are ignored even when they have stronger RSSI than admitted ones."""
    orch, registry, _store, _mesh, _ = _build(rssi_floor_dbm=-70)
    # `NODE_A` is below floor, `NODE_B` is above — `NODE_B` wins despite `NODE_A` not being weakest.
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-72.0, when=_T0)
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-65.0, when=_T0)
    orch.reconcile()
    assert orch.assignments() == {TAG_A_MAC: WP2_DEVICE}


# ── Staleness ───────────────────────────────────────────────────────


def test_stale_observation_dropped_from_closest_pick() -> None:
    """An observation older than stale_obs_sec is excluded; the next-best wins."""
    orch, registry, _store, _mesh, clock = _build(stale_obs_sec=30, debounce_sec=0)
    # `NODE_A` sees the tag at strong RSSI but the observation is old.
    old_when = clock()
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=old_when)
    clock.advance(60)
    # Fresh sighting from `NODE_B` only.
    _ingest(registry, device_id=WP2_DEVICE, mac=TAG_A_MAC, rssi=-75.0, when=clock())

    orch.reconcile()
    # NODE_A's -55 should be filtered out by staleness; `NODE_B` takes ownership.
    assert orch.assignments() == {TAG_A_MAC: WP2_DEVICE}


# ── Debounce ────────────────────────────────────────────────────────


def test_debounce_defers_rapid_state_changes() -> None:
    """A flip back inside the debounce window doesn't write — but the next reconcile after the window does."""
    orch, registry, _store, mesh, clock = _build(hysteresis_dbm=0, debounce_sec=10)

    # Initial: `NODE_A` wins.
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]

    # 2 s later, tag vanishes from `NODE_A` → would normally turn off, but
    # debounce_sec=10 holds the write.
    clock.advance(2)
    _ingest(
        registry,
        device_id=WP1_DEVICE,
        mac=0xDEAD,  # nonzero unrelated MAC so registry prunes NODE_A's TAG_A observation
        rssi=-99.0,
        when=clock(),
    )
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]  # still just the one write

    # Advance past the debounce window; the deferred off-write fires.
    clock.advance(15)
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, True), (WP1_DEVICE, False)]


# ── Idempotency ─────────────────────────────────────────────────────


def test_reconcile_with_no_changes_writes_nothing() -> None:
    """Calling reconcile() repeatedly with stable state produces no extra writes."""
    orch, registry, _store, mesh, clock = _build(debounce_sec=0)
    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    orch.reconcile()
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, True)]


# ── Uncommissioned device ──────────────────────────────────────────


def test_uncommissioned_device_is_skipped() -> None:
    """A device with no NodeConfig in the store does not get a write attempt."""
    orch, registry, store, mesh, clock = _build()
    # Remove NODE_A's config so it's "uncommissioned".
    store.delete(NodeConfig, WP1_ID)

    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()

    # Logically `NODE_A` should be "assigned" (it's the closest), but the write is
    # skipped because we won't drive identify on a device the operator hasn't
    # accepted. The assignment is recorded internally regardless.
    assert orch.assignments() == {TAG_A_MAC: WP1_DEVICE}
    assert mesh.set_desired_property.call_args_list == []


# ── Failed write: stand down, do not re-issue ──────────────────────


def test_a_failed_write_is_not_re_issued_when_the_device_returns() -> None:
    """The lamp that lights minutes late, beside someone who did not ask.

    reconcile() runs several times a second at poll cadence, so an
    unrecorded failure would mean re-issuing the write until it stuck —
    which is exactly the delayed identify the one-poll verdict exists to prevent. The
    orchestrator spends its one attempt per state change and stands down;
    the device coming back is not itself a reason to light the LED, because
    by then the tag may be two rows away.
    """
    orch, registry, _store, mesh, clock = _build(debounce_sec=0)
    # get_node returns None → identify_device returns False, no mesh write.
    mesh.get_node.return_value = None

    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert _identify_calls(mesh) == []

    # The device comes back. Nothing about the assignment changed, so nothing
    # is written.
    online = MagicMock()
    online.status = ConnectionStatus.ONLINE
    mesh.get_node.return_value = online
    orch.reconcile()
    orch.reconcile()
    assert _identify_calls(mesh) == [], (
        f"a write that did not land must not be re-issued on a later reconcile; got {_identify_calls(mesh)!r}"
    )


def test_standing_down_does_not_wedge_the_next_real_transition() -> None:
    """Standing down is per state change, not permanent.

    The failed ON is spent, but when the tag leaves and the assignment
    genuinely changes, the orchestrator writes again — otherwise one
    unreachable moment would silence the LED for the life of the process.
    """
    orch, registry, _store, mesh, clock = _build(debounce_sec=0)
    mesh.get_node.return_value = None

    _ingest(registry, device_id=WP1_DEVICE, mac=TAG_A_MAC, rssi=-55.0, when=clock())
    orch.reconcile()
    assert _identify_calls(mesh) == []

    online = MagicMock()
    online.status = ConnectionStatus.ONLINE
    mesh.get_node.return_value = online
    # The tag goes stale: the assignment drops, so the desired state changes.
    clock.advance(seconds=60)
    orch.reconcile()
    assert _identify_calls(mesh) == [(WP1_DEVICE, False)]
