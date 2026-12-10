# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Diff-gate treatment of the poll-schedule facts.

Two fields arrive together and must be treated as opposites by the emit diff
(``poll_interval_sec`` sits with ``next_poll_at``: it is the measured cycle and
moves with poll timing):

  next_poll_at  advances by one cadence on EVERY successful poll. Included in
                the diff it would replace every device's VM on every cycle for
                a fleet whose state never changed — the churn the gate stops.
  failed_polls  changes only when a poll is missed, which is precisely the
                transition the freshness widget exists to show. Dropping it
                would leave the widget green through a node going dark.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.aggregate.view_model_cache import ViewModelCache
from src.core.devices.aggregate.vm_build_inputs import VMBuildInputs
from src.core.devices.node_domain import ConnectivityState, MotionObservation
from src.core.devices.rules.build_node_view_model import build_node_view_model
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

_TS = datetime(2026, 6, 17, 12, 0, tzinfo=UTC)


def _node(mac: str = "AA:BB:CC:DD:EE:01") -> MagicMock:
    node = MagicMock()
    node.device_id = mac
    node.feature_set_names = {NODE_SET, "envsns"}
    node.device_type = "env_sensor"
    # A MagicMock would hand the resolver a mock where it expects the node's
    # inter-poll motion observation; an un-polled node has none.
    node.motion = MotionObservation(prev_cur_ang=None, cur_ang=None, delta_deg=None, observed_at=None)
    node.is_online = True
    node.connectivity = ConnectivityState(
        status="online",
        poll_count=10,
        response_count=10,
        last_seen=1_700_000_000.0,
        max_failed_polls=3,
        next_poll_at=1_700_000_005.0,
        poll_interval_sec=5.0,
    )
    feature_data: dict[str, dict] = {
        "envsns": {"air_temp": 21.0, "humidity": 40.0, "sensor_ok": True},
        NODE_SET: {},
        "pwr": {},
    }
    node.get_feature_data = lambda fs: feature_data.get(fs)
    return node


def _builder(*, node: Any, now: Any, node_id: Any, name: Any, **kwargs: Any) -> Any:
    return build_node_view_model(
        node=node,
        now=now,
        node_id=node_id,
        name=name,
        fleet_ctx=kwargs.get("ctx"),
        active_alarm_count=kwargs.get("active_alarm_count", 0),
        has_unacknowledged=kwargs.get("has_unacknowledged", False),
        node_status=kwargs.get("node_status"),
    )


def _cache_with(node: MagicMock) -> ViewModelCache:
    cache = ViewModelCache(node_vm_builder=_builder)
    cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1", name="Row 1"), now=_TS)
    return cache


def test_view_model_publishes_the_poll_schedule() -> None:
    node = _node()
    vm = _cache_with(node).get_node_vm("N-1")

    assert vm is not None
    assert vm.failed_polls == 0
    assert vm.max_failed_polls == 3
    assert vm.poll_interval_sec == 5.0
    assert vm.next_poll_at == datetime.fromtimestamp(1_700_000_005.0, tz=UTC)


def test_next_poll_at_advancing_alone_emits_nothing() -> None:
    node = _node()
    cache = _cache_with(node)

    node.connectivity.next_poll_at = 1_700_000_010.0
    changed = cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1", name="Row 1"), now=_TS)

    assert changed == []


def test_a_missed_poll_emits() -> None:
    node = _node()
    cache = _cache_with(node)

    # One missed poll: still nominally ONLINE, but the widget must go amber.
    node.connectivity.failed_polls = 1
    node.connectivity.next_poll_at = 1_700_000_010.0
    changed = cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1", name="Row 1"), now=_TS)

    assert len(changed) == 1
    assert cache.get_node_vm("N-1").failed_polls == 1


def test_a_cadence_change_is_served_without_counting_as_a_change() -> None:
    """``pollIntervalSec`` is the measured poll cycle, and it jitters from poll to poll.

    In the change key it made most polls of a still device count as a change.
    Out of it, a real cadence edit still reaches the next read, because the
    cache stores every rebuild.
    """
    node = _node()
    cache = _cache_with(node)
    version = cache.version

    node.connectivity.poll_interval_sec = 60.0
    changed = cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1", name="Row 1"), now=_TS)

    assert changed == []
    assert cache.version == version
    vm = cache.get_node_vm("N-1")
    assert vm is not None
    assert vm.poll_interval_sec == 60.0


def test_a_poll_that_changes_nothing_still_serves_its_freshness() -> None:
    """The change key leaves out when a device was heard, but the served VM must not.

    A held device's every poll rebuilds a VM that differs from the cached one only
    in REQUEST_TIME fields. Nothing changed, so nothing is announced; the stored VM
    still has to be the new one, or `lastSeen` reads as the time of the device's
    last state change rather than of its last poll.
    """
    node = _node()
    cache = _cache_with(node)
    version = cache.version

    node.connectivity.last_seen = 1_700_000_005.0
    node.connectivity.next_poll_at = 1_700_000_010.0
    changed = cache.recompute_for_node(node, {}, inputs=VMBuildInputs(node_id="N-1", name="Row 1"), now=_TS)

    assert changed == []
    assert cache.version == version
    vm: Any = cache.get_node_vm("N-1")
    assert vm is not None
    assert vm.last_seen == datetime.fromtimestamp(1_700_000_005.0, tz=UTC)
    assert vm.next_poll_at == datetime.fromtimestamp(1_700_000_010.0, tz=UTC)
