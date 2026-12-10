# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The reference application's golden-master act script.

The fixed scripted sequence its golden characterizes: the reference
application (``src.composition.demo``) on the ``demo_default`` scenario.
Every verb here is an existing ``E2EHarness`` / ``NodeHandle`` capability
(``tests/e2e/README.md``); the recorder and its capture hooks are
``_capture.py``'s. ``DEMO_ACTS`` is an ordered list of ``(name, async
fn(harness, recorder))``, driven by ``run_demo_capture``; every act ends by
capturing the hot list, except the final breadth sweep, which captures the
full corpus and the database instead.

Any other product's golden builds its own act script on the same recorder,
and the framework's kit (``_capture``, ``_normalize``, ``_diff``, ``_master``)
is what both share.

Determinism knobs specific to this fleet, on top of ``_pin_mock_wallclocks``
and ``neutralize_realtime_mock_loops``: the connectivity-degraded node
(tst_node-5, ``ConnectivityIssueNode``) decides its mode from ``random`` and
the REAL event-loop clock (``asyncio.get_event_loop().time()``), and a flaky
poll does a real ``asyncio.sleep(15)``. Neither is under the TestClock, so it
is pinned to a deterministic "normal" mode for the capture
(``_neutralize_connectivity_flakiness``): every poll is answered, no
wall-clock mode re-decision fires, and the capture is both fast and
reproducible.
"""

from __future__ import annotations

from pathlib import Path as _Path
from typing import TYPE_CHECKING, Any

from tests.golden._capture import (
    DEVICE_VIEW_MODEL_TEMPLATE,
    GoldenRecorder,
    derive_fleet_get_paths,
    neutralize_realtime_mock_loops,
    serialized_poll,
    settle,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    ActFn = Callable[[Any, "GoldenRecorder"], Awaitable[None]]


def _node_id(harness: Any, device_id: str) -> str:
    """Resolve a scenario device id to its auto-commissioned node id
    (``node-<device_id>`` — deterministic, device-derived)."""
    return str(harness.node_id_for(device_id))


# Scenario device ids (src/simulation/mock/scenarios/builtin/demo_default.yaml).
DEMO_NODE_FW1 = "tst_node-1"  # firmware_update — generic node
DEMO_NODE_FW2 = "tst_node-2"  # firmware_update — generic node
DEMO_NODE_FW3 = "tst_node-3"  # firmware_update — generic node
DEMO_NODE_FW4 = "tst_node-4"  # firmware_update — generic node
DEMO_NODE_CONNECTIVITY = "tst_node-5"  # connectivity_issue — link-degraded node
DEMO_NODE_ENV_NOMINAL = "tst_node-6"  # envsensor — nominal (~22 C)
DEMO_NODE_ENV_ALARM = "tst_node-7"  # envsensor — parked over temp_high (~68 C)
DEMO_ALL_NODES = (
    DEMO_NODE_FW1,
    DEMO_NODE_FW2,
    DEMO_NODE_FW3,
    DEMO_NODE_FW4,
    DEMO_NODE_CONNECTIVITY,
    DEMO_NODE_ENV_NOMINAL,
    DEMO_NODE_ENV_ALARM,
)

# ENVSNS_ALM_TEMP_HIGH — bit 0 of envsns_alarm_id_t (features_desc.py).
_ENVSNS_ALM_TEMP_HIGH = 0
# A temperature comfortably above the default 60 C temp_high threshold (drift is
# +/-0.5 C, so the reading stays alarmed), then a nominal value comfortably below
# temp_high - alarm_hyst (60 - 2 = 58 C) so the bit clears and returns to normal.
_ENVSNS_TEMP_ALARM_C = 75.0
_ENVSNS_TEMP_NOMINAL_C = 22.0

# The hot list and the device-scoped templates name only routes the reference
# application serves: its corpus holds core routes only (every entry's packs are
# ["core"]), so a route a pack adds never enters it.
DEMO_HOT_LIST_PATHS: tuple[str, ...] = (
    "/api/v1/nodes",
    "/api/v1/devices/view-models",
    "/api/v1/alarms",
)

DEMO_DEVICE_SCOPED_GET_TEMPLATES: tuple[str, ...] = (
    "/api/v1/nodes/{node_id}",
    DEVICE_VIEW_MODEL_TEMPLATE,
    "/api/v1/nodes/{node_id}/properties/sync",
    "/api/v1/nodes/{node_id}/event-log",
    "/api/v1/nodes/{node_id}/nv-config",
    "/api/v1/nodes/{node_id}/advanced/schema",
    "/api/v1/nodes/{node_id}/advanced/values",
    "/api/v1/nodes/{node_id}/alarms",
    "/api/v1/nodes/{node_id}/asset-tags",
)

# The reference application's OWN OpenAPI snapshot drives the fleet corpus, so a
# new endpoint shows up in the next capture as a reviewable diff.
DEMO_OPENAPI_SNAPSHOT_PATH = _Path(__file__).resolve().parents[1] / "snapshots" / "demo.openapi.json"


def _neutralize_connectivity_flakiness(harness: Any) -> None:
    """Pin every ConnectivityIssueNode to a deterministic, always-answering mode.

    ``ConnectivityIssueNode`` (demo_default.yaml's link-degraded node) is the
    demo fleet's real-time/RNG coupling: it timed its mode transitions off the
    REAL event-loop clock (``asyncio.get_event_loop().time()`` — untouched by
    ``_pin_mock_wallclocks``, which only pins ``base_node._get_loop_time``) and a
    flaky poll does a real ``asyncio.sleep(15)`` before timing out. Left alone it
    would make the capture wall-clock-dependent (a mode re-decision drawing fresh
    ``random`` values at a wall-raced point) AND slow (10 s gateway RPC timeout
    per dropped poll). Forcing ``normal`` + an infinite ``mode_end_time`` makes it
    answer every poll deterministically and never re-decide, as
    ``neutralize_realtime_mock_loops`` disarms a mock's own timer loop. The node
    still registers and appears in the corpus as a healthy generic node.
    """
    from src.simulation.mock.nodes.connectivity import ConnectivityIssueNode

    for node in harness.nodes.values():
        if isinstance(node, ConnectivityIssueNode):
            node.current_mode = "normal"
            node.mode_end_time = float("inf")


def _demo_node_ids(harness: Any) -> list[str]:
    """Commissioned node ids for every scenario node, in device-id order.

    Defensive against a node that has not been commissioned yet (no poll has
    landed): such a node is skipped rather than raising. The set is deterministic
    given the seeded RNG + serialized polls, so a skipped node is a stable
    absence, not a flake.
    """
    ids: list[str] = []
    for device_id in sorted(harness.nodes):
        try:
            ids.append(str(harness.node_id_for(device_id)))
        except KeyError:
            continue
    return ids


async def _demo_finish_act(recorder: GoldenRecorder, *, touched: tuple[str, ...] = ()) -> None:
    """Demo act epilogue — ``_capture.finish_act`` over the demo hot list.

    Captures ``DEMO_HOT_LIST_PATHS``, then the touched devices' view-models.
    """
    recorder.touch(*touched)
    for path in DEMO_HOT_LIST_PATHS:
        await recorder.record_get(path)
    seen: list[str] = []
    for node_id in touched:
        if node_id not in seen:
            seen.append(node_id)
            await recorder.record_get(DEVICE_VIEW_MODEL_TEMPLATE.format(node_id=node_id))


async def _demo_capture_full_corpus(recorder: GoldenRecorder, harness: Any) -> None:
    """The demo breadth sweep: every derived demo fleet GET + every
    core device-scoped template instantiated for every commissioned node."""
    for path in derive_fleet_get_paths(DEMO_OPENAPI_SNAPSHOT_PATH):
        await recorder.record_get(path)
    for node_id in _demo_node_ids(harness):
        for template in DEMO_DEVICE_SCOPED_GET_TEMPLATES:
            await recorder.record_get(template.format(node_id=node_id))


async def act_d0_boot_advertise_first_poll(harness: Any, recorder: GoldenRecorder) -> None:
    """D0 — auto-commission, node ids, registration, first-ingest
    VM emission across the whole demo fleet."""
    await harness.advertise()
    await serialized_poll(harness)
    await _demo_finish_act(recorder, touched=tuple(_demo_node_ids(harness)))


async def act_d1_steady_state(harness: Any, recorder: GoldenRecorder) -> None:
    """D1 — diff-gate quiescence: three polls on unchanged state
    should emit few/no VM events."""
    for _ in range(3):
        await serialized_poll(harness)
    await _demo_finish_act(recorder)


async def act_d2_envsns_alarm_raise_rtn_ack(harness: Any, recorder: GoldenRecorder) -> None:
    """D2 — the demo's own environmental (envsns) alarm lifecycle, characterized
    where it is actually observable: the accumulated feature data at
    ``/advanced/values``, driven across the fixed ``temp_high`` threshold on the
    nominal environmental-sensor node. This is the one threshold-crossing act of
    the demo master.

    envsns alarms are fixed-threshold on the DEVICE (evaluated from the reading
    with hysteresis, no gateway-side threshold profile). The act records the
    lifecycle in the envsns feature data: raise (over threshold ->
    ``alarm``/``alarms_active`` bit 0), return-to-normal (recovers past
    ``temp_high`` minus hysteresis -> ``alarms_rtn`` bit 0), and acknowledge (an
    ``envsns.alarms_ack`` write clears the RTN bit). The alarm itself, typed by
    the demo pack's alarm catalog, is in the hot-list reads that close the act."""
    env_node_id = _node_id(harness, DEMO_NODE_ENV_NOMINAL)
    node = harness.nodes[DEMO_NODE_ENV_NOMINAL]
    values_path = f"/api/v1/nodes/{env_node_id}/advanced/values"
    temp_high_bit = 1 << _ENVSNS_ALM_TEMP_HIGH

    # Raise — the reading crosses temp_high (drift keeps it above); the bit latches.
    node.set_reading(air_temp=_ENVSNS_TEMP_ALARM_C)
    await serialized_poll(harness)
    raised = await recorder.record_get(values_path, key=f"{values_path}#alarm-raised")
    active = int(raised.json()["data"]["values"]["envsns"]["alarms_active"]["reported"])
    if not active & temp_high_bit:
        msg = f"D2: envsns TEMP_HIGH did not latch on {env_node_id}; alarms_active={active}"
        raise AssertionError(msg)

    # Return-to-normal — the reading recovers past temp_high - hyst; the bit clears.
    node.set_reading(air_temp=_ENVSNS_TEMP_NOMINAL_C)
    await serialized_poll(harness)
    rtn = await recorder.record_get(values_path, key=f"{values_path}#alarm-rtn")
    rtn_bits = int(rtn.json()["data"]["values"]["envsns"]["alarms_rtn"]["reported"])
    if not rtn_bits & temp_high_bit:
        msg = f"D2: envsns TEMP_HIGH did not return-to-normal on {env_node_id}; alarms_rtn={rtn_bits}"
        raise AssertionError(msg)

    # Acknowledge — write envsns.alarms_ack (RW, fire-and-forget); on delivery the
    # node clears the RTN bit (the canonical self-clearing ack register).
    ack = await recorder.record_request(
        "PATCH",
        f"/api/v1/nodes/{env_node_id}/advanced/properties/envsns/alarms_ack",
        json_body={"value": temp_high_bit},
        key=f"/api/v1/nodes/{env_node_id}/advanced/properties/envsns/alarms_ack#ack",
    )
    if ack.status_code != 200:
        msg = f"D2: envsns alarms_ack write failed: {ack.status_code} {ack.text}"
        raise AssertionError(msg)
    await serialized_poll(harness)  # delivers the ack; the node clears alarms_rtn
    await recorder.record_get(values_path, key=f"{values_path}#alarm-acked")
    await _demo_finish_act(recorder, touched=(env_node_id,))


async def act_d3_node_offline(harness: Any, recorder: GoldenRecorder) -> None:
    """D3 — single-node outage: one generic node goes dark.
    Serialized polls like everywhere else; ``pin_offline_detection`` removes the
    real-monotonic retry coupling so the OFFLINE flip lands on a fixed poll."""
    harness.pin_offline_detection()
    harness.node(DEMO_NODE_FW1).offline()
    for _ in range(3):
        await serialized_poll(harness)
    await _demo_finish_act(recorder, touched=(_node_id(harness, DEMO_NODE_FW1),))


async def act_d4_node_rejoin(harness: Any, recorder: GoldenRecorder) -> None:
    """D4 — rejoin observers, RTN of the offline alarm, full-read
    baseline (re-registration arms ``needs_full_read``), NV-push replay."""
    handle = harness.node(DEMO_NODE_FW1)
    handle.online()
    await handle.simulate_udp_register()
    await settle()
    for _ in range(2):
        await serialized_poll(harness)
    await _demo_finish_act(recorder, touched=(_node_id(harness, DEMO_NODE_FW1),))


async def act_d5_offline_queued_rw_nv_write(harness: Any, recorder: GoldenRecorder) -> None:
    """D5 (core RW_NV) — offline-queue semantics against a CORE
    persistent property: an RW_NV write to ``envsns.temp_high`` on an OFFLINE
    environmental-sensor node queues (SyncStatus.OFFLINE + nv_config persistence),
    then delivers on rejoin via the requeue observer + nv-push replay.

    ``envsns.temp_high`` is an RW_NV (persistent) property on a framework feature
    set, so the queue-on-offline path is exercised on the framework's own data."""
    env_node_id = _node_id(harness, DEMO_NODE_ENV_NOMINAL)
    handle = harness.node(DEMO_NODE_ENV_NOMINAL)
    sync_path = f"/api/v1/nodes/{env_node_id}/properties/sync"

    harness.pin_offline_detection()  # re-assert: acts stay order-independent
    handle.offline()
    for _ in range(2):  # max_failed_polls=2 -> deterministic OFFLINE flip
        await serialized_poll(harness)

    resp = await recorder.record_request(
        "PATCH",
        f"/api/v1/nodes/{env_node_id}/advanced/properties/envsns/temp_high",
        json_body={"value": 65.0},  # envsns.temp_high is RW_NV (persistent)
    )
    body = resp.json()
    if resp.status_code != 200 or body["data"]["status"] != "queued":
        msg = f"D5: expected queued offline write, got {resp.status_code} {body!r}"
        raise AssertionError(msg)
    await recorder.record_get(sync_path, key=f"{sync_path}#queued")

    handle.online()
    await handle.simulate_udp_register()  # requeues OFFLINE -> PENDING
    await settle()
    for _ in range(2):
        await serialized_poll(harness)
    await recorder.record_get(sync_path, key=f"{sync_path}#after-rejoin")
    await _demo_finish_act(recorder, touched=(env_node_id,))


async def act_d6_gateway_restart(harness: Any, recorder: GoldenRecorder) -> None:
    """D6 — rehydration from DB, boot-id rollover (the recorder
    resets its event cursor on the fresh bus), VM rebuild. Nodes, DB, and bus
    survive; the fleet re-registers on the first post-boot advertisement.

    The connectivity node keeps the pinned-normal state set before D0 (it lives on
    the surviving node object), so the post-restart fleet is deterministic too."""
    await harness.restart_gateway()
    await harness.advertise()
    await serialized_poll(harness)
    await _demo_finish_act(recorder, touched=tuple(_demo_node_ids(harness)))


async def act_d7_final_sweep(_harness: Any, recorder: GoldenRecorder) -> None:
    """D7 — end-state breadth: full derived demo API corpus and DB
    end-state dump. No hot list — the corpus covers it."""
    await _demo_capture_full_corpus(recorder, _harness)
    recorder.dump_db()


DEMO_ACTS: list[tuple[str, ActFn]] = [
    ("D0-boot-advertise-first-poll", act_d0_boot_advertise_first_poll),
    ("D1-steady-state", act_d1_steady_state),
    ("D2-envsns-alarm-raise-rtn-ack", act_d2_envsns_alarm_raise_rtn_ack),
    ("D3-node-offline", act_d3_node_offline),
    ("D4-node-rejoin", act_d4_node_rejoin),
    ("D5-offline-queued-rw-nv-write", act_d5_offline_queued_rw_nv_write),
    ("D6-gateway-restart", act_d6_gateway_restart),
    ("D7-final-sweep", act_d7_final_sweep),
]


async def run_demo_capture(harness: Any) -> dict[str, Any]:
    """Drive the DEMO act script and return the three raw artifacts.

    Uses ``_capture``'s recorder and realtime-loop neutralizer, adds the
    demo-fleet connectivity neutralizer, and iterates ``DEMO_ACTS``. The caller
    (test_golden_master_demo.py) owns normalization, packs-tagging, compare,
    and the UPDATE_GOLDEN / GOLDEN_CHECK_REPRO rituals."""
    neutralize_realtime_mock_loops(harness)
    _neutralize_connectivity_flakiness(harness)
    recorder = GoldenRecorder(harness)
    for name, act_fn in DEMO_ACTS:
        recorder.begin_act(name)
        await act_fn(harness, recorder)
    return recorder.artifacts()
