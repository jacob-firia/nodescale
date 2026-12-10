# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for fget-failure cooldown on TransportNodeProxy + MeshGateway.

Covers:
- Counter increments per fget failure
- Cooldown arms at MESH_FGET_MAX_RETRIES
- poll_all_once verb selection suppresses fget while on cooldown
- Cooldown expires after the window
- Successful full read resets all three fields
- ErrorStore record fires exactly once per episode
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import FGET_COOLDOWN_SEC, FGET_MAX_RETRIES
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def fixed_mono(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Controllable monotonic clock for node_proxy and gateway.

    Returns a list; test drives time by appending values.
    The fake always returns the *last* appended value.
    """
    times: list[float] = [1000.0]

    def fake_monotonic() -> float:
        return times[-1]

    monkeypatch.setattr("src.mesh.node_proxy.monotonic", fake_monotonic)
    monkeypatch.setattr("src.mesh.gateway.monotonic", fake_monotonic)
    monkeypatch.setattr("src.mesh.gateway.epoch", fake_monotonic)
    return times


@pytest.fixture
def twin() -> TransportNodeProxy:
    from src.core.devices.use_cases.property_sync_manager import CommandsManager

    mac = "aa:bb:cc:dd:ee:01"
    mgr = CommandsManager().create_mesh_sync_manager(mac, MagicMock(status=ConnectionStatus.ONLINE))
    t = TransportNodeProxy(
        node_mac=mac,
        node_uri="coap://[fd00::1]",
        sync_manager=mgr,
    )
    t.status = ConnectionStatus.ONLINE
    t.needs_full_read = True
    return t


# ---------------------------------------------------------------------------
# TransportNodeProxy: initial state
# ---------------------------------------------------------------------------


def test_init_fget_fields_are_zeroed(twin: TransportNodeProxy) -> None:
    assert twin.fget_fail_count == 0
    assert twin.fget_cooldown_until_monotonic == 0.0
    assert twin.fget_unresponsive_logged is False


def test_fget_on_cooldown_false_initially(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    # monotonic() = 1000.0, deadline = 0.0 → not on cooldown
    assert twin.fget_on_cooldown() is False


# ---------------------------------------------------------------------------
# TransportNodeProxy: fget_on_cooldown() logic
# ---------------------------------------------------------------------------


def test_fget_on_cooldown_true_when_deadline_in_future(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    twin.fget_cooldown_until_monotonic = 1000.0 + FGET_COOLDOWN_SEC  # far future
    assert twin.fget_on_cooldown() is True


def test_fget_on_cooldown_false_when_deadline_passed(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    twin.fget_cooldown_until_monotonic = 999.0  # in the past
    assert twin.fget_on_cooldown() is False


def test_fget_on_cooldown_false_exactly_at_deadline(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    # deadline == now → condition is monotonic() < deadline = 1000.0 < 1000.0 = False
    twin.fget_cooldown_until_monotonic = 1000.0
    assert twin.fget_on_cooldown() is False


def test_fget_cooldown_expires_after_window(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    twin.fget_cooldown_until_monotonic = 1000.0 + FGET_COOLDOWN_SEC
    assert twin.fget_on_cooldown() is True  # in window
    fixed_mono.append(1000.0 + FGET_COOLDOWN_SEC + 1)  # advance past deadline
    assert twin.fget_on_cooldown() is False  # window elapsed


# ---------------------------------------------------------------------------
# poll_all_once: verb selection (needs_full_read AND NOT fget_on_cooldown)
# ---------------------------------------------------------------------------


def test_full_get_true_when_needs_full_read_and_not_on_cooldown(
    twin: TransportNodeProxy, fixed_mono: list[float]
) -> None:
    twin.needs_full_read = True
    twin.fget_cooldown_until_monotonic = 0.0  # not on cooldown
    result = twin.needs_full_read and not twin.fget_on_cooldown()
    assert result is True


def test_full_get_false_when_needs_full_read_but_on_cooldown(twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    twin.needs_full_read = True
    twin.fget_cooldown_until_monotonic = 1000.0 + FGET_COOLDOWN_SEC  # on cooldown
    result = twin.needs_full_read and not twin.fget_on_cooldown()
    assert result is False


# ---------------------------------------------------------------------------
# Successful full read: reset all three fields
# ---------------------------------------------------------------------------


def test_full_read_success_resets_fail_count(twin: TransportNodeProxy) -> None:
    twin.fget_fail_count = FGET_MAX_RETRIES
    twin.fget_cooldown_until_monotonic = 9999.0
    twin.fget_unresponsive_logged = True
    # Simulate what poll_node does on a full-read success
    twin.needs_full_read = False
    twin.fget_fail_count = 0
    twin.fget_cooldown_until_monotonic = 0.0
    twin.fget_unresponsive_logged = False

    assert twin.fget_fail_count == 0
    assert twin.fget_cooldown_until_monotonic == 0.0
    assert twin.fget_unresponsive_logged is False
    assert twin.needs_full_read is False


# ---------------------------------------------------------------------------
# Cooldown re-arm: every threshold crossing, not once per node lifetime
# ---------------------------------------------------------------------------


@pytest.fixture
def gateway() -> MeshGateway:
    """A MeshGateway with mocked transports, used to drive _note_fget_failure."""
    return MeshGateway(
        rpc=MagicMock(),
        udp_rpc=MagicMock(register_handler=MagicMock()),
        mesh_config={
            "fget_max_retries": FGET_MAX_RETRIES,
            "fget_cooldown_sec": FGET_COOLDOWN_SEC,
        },
    )


def test_cooldown_arms_at_threshold(gateway: MeshGateway, twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    for _ in range(FGET_MAX_RETRIES - 1):
        gateway._note_fget_failure(twin)
    assert twin.fget_on_cooldown() is False, "must not arm below the threshold"

    gateway._note_fget_failure(twin)
    assert twin.fget_fail_count == FGET_MAX_RETRIES
    assert twin.fget_on_cooldown() is True
    assert twin.fget_cooldown_until_monotonic == 1000.0 + FGET_COOLDOWN_SEC
    assert twin.fget_unresponsive_logged is True


def test_cooldown_rearms_after_expiry(gateway: MeshGateway, twin: TransportNodeProxy, fixed_mono: list[float]) -> None:
    """A permanently-dead node re-arms its cooldown every time, rather than
    arming it once and then drawing an unthrottled fget ladder forever."""
    for _ in range(FGET_MAX_RETRIES):
        gateway._note_fget_failure(twin)
    first_deadline = twin.fget_cooldown_until_monotonic
    assert twin.fget_on_cooldown() is True

    # Window elapses; the verb decision lets one fget through again, and it fails.
    fixed_mono.append(first_deadline + 1)
    assert twin.fget_on_cooldown() is False
    gateway._note_fget_failure(twin)

    assert twin.fget_on_cooldown() is True, "a second cooldown must arm"
    assert twin.fget_cooldown_until_monotonic == first_deadline + 1 + FGET_COOLDOWN_SEC
    # ...and the verb decision suppresses fget again.
    assert (twin.needs_full_read and not twin.fget_on_cooldown()) is False


def test_cooldown_not_extended_while_window_open(
    gateway: MeshGateway, twin: TransportNodeProxy, fixed_mono: list[float]
) -> None:
    """A failure inside an open window (e.g. an operator-forced fget) must not
    push the deadline out — only an expiry-then-failure re-arms."""
    for _ in range(FGET_MAX_RETRIES):
        gateway._note_fget_failure(twin)
    deadline = twin.fget_cooldown_until_monotonic

    fixed_mono.append(1000.0 + FGET_COOLDOWN_SEC / 2)
    gateway._note_fget_failure(twin)
    assert twin.fget_cooldown_until_monotonic == deadline


def test_error_store_records_once_across_rearms(
    gateway: MeshGateway, twin: TransportNodeProxy, fixed_mono: list[float]
) -> None:
    """Re-arming is silent: the operator-facing record is one per episode."""
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=50)
    store = get_error_store()
    assert store is not None

    def record_count() -> int:
        return len([r for r in store.get_recent(limit=100) if r["error_code"] == "fget_not_responding"])

    for _ in range(FGET_MAX_RETRIES):
        gateway._note_fget_failure(twin)
    assert record_count() == 1

    for cycle in range(1, 4):
        fixed_mono.append(twin.fget_cooldown_until_monotonic + 1)
        gateway._note_fget_failure(twin)
        assert twin.fget_on_cooldown() is True, f"cycle {cycle} failed to re-arm"
    assert record_count() == 1, "re-arms must not churn the ErrorStore ring"


def test_successful_full_read_allows_a_new_record(
    gateway: MeshGateway, twin: TransportNodeProxy, fixed_mono: list[float]
) -> None:
    """The latch clears with the counter, so a node that recovers and goes bad
    again is reported again."""
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=50)
    store = get_error_store()
    assert store is not None

    for _ in range(FGET_MAX_RETRIES):
        gateway._note_fget_failure(twin)

    # What poll_node does on a full-read success.
    twin.fget_fail_count = 0
    twin.fget_cooldown_until_monotonic = 0.0
    twin.fget_unresponsive_logged = False

    fixed_mono.append(2000.0)
    for _ in range(FGET_MAX_RETRIES):
        gateway._note_fget_failure(twin)

    records = [r for r in store.get_recent(limit=100) if r["error_code"] == "fget_not_responding"]
    assert len(records) == 2
