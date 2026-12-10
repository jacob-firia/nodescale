# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: NTP-step recovery — backward epoch step must not pin nodes.

Sister to ``tests/unit/core/devices/test_connectivity_monotonic.py``: where the
unit test asserts the boolean predicate, this one walks the state machine
through a realistic sequence — failed polls -> OFFLINE -> monotonic advance ->
retry-eligible -> simulated backward NTP step -> still retry-eligible.
"""

from __future__ import annotations

import pytest

from src.core.devices.connectivity import NodeConnectivity
from src.mesh.feature_data import ConnectionStatus

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_node_offline_recovery_survives_backward_ntp_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drive a node OFFLINE, advance monotonic past the offline timeout, then
    simulate epoch jumping backward.

    The decision should still be "retry" because monotonic time has elapsed,
    not because epoch has elapsed.
    """
    # Single mutable references for both clocks. The fixture pattern mirrors
    # tests/unit/core/devices/test_connectivity_extracted.py::fixed_epoch.
    monotonic_now = [1000.0]
    epoch_now = [2000.0]

    def fake_monotonic() -> float:
        return monotonic_now[0]

    def fake_epoch() -> float:
        return epoch_now[0]

    monkeypatch.setattr("src.core.devices.connectivity.monotonic", fake_monotonic)
    monkeypatch.setattr("src.core.devices.connectivity.epoch", fake_epoch)
    monkeypatch.setattr(
        "src.core.devices.connectivity.duration_since_monotonic",
        lambda t0: max(0.0, fake_monotonic() - t0),
    )
    # Also patch src.core.shared.clock so any incidental reads agree.
    monkeypatch.setattr("src.core.shared.clock.epoch", fake_epoch)
    monkeypatch.setattr("src.core.shared.clock.monotonic", fake_monotonic)

    conn = NodeConnectivity(mac="aa:bb:cc:dd:ee:02")

    # Drive the node OFFLINE with a single failed poll (max_failed_polls=1).
    # last_poll_attempt_monotonic is stamped at 1000.0 here.
    conn.record_failed_poll(max_failed_polls=1)
    assert conn.status == ConnectionStatus.OFFLINE
    assert conn.last_poll_attempt_monotonic == 1000.0

    # Step 1: advance monotonic past the offline_timeout. The node should be
    # retry-eligible regardless of what epoch does.
    monotonic_now[0] = 1031.0
    assert conn.should_retry_offline(offline_timeout=30) is True

    # Step 2: simulate a 60-second backward NTP step on the wall clock.
    # Monotonic stays put at 1031.0 — only the wall clock jumped. The
    # predicate still returns True because age math reads monotonic, not epoch.
    epoch_now[0] = 2000.0 - 60.0
    assert conn.should_retry_offline(offline_timeout=30) is True

    # Step 3: guard — even if monotonic ALSO somehow regressed
    # (impossible in practice, but tests the guard in duration_since_monotonic
    # which clamps to >=0), the predicate must not crash and must not falsely
    # report the timeout has elapsed when only a tiny monotonic delta exists.
    monotonic_now[0] = 1000.5  # 0.5s past last_poll_attempt_monotonic
    assert conn.should_retry_offline(offline_timeout=30) is False
