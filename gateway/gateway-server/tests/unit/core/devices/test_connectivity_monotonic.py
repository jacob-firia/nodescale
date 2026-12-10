# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit test: should_retry_offline survives wall-clock backward jump.

Age math for the OFFLINE -> retry decision
must use the monotonic clock so that an NTP backward step on the wall clock
cannot pin nodes OFFLINE indefinitely by making the elapsed delta negative.
"""

from __future__ import annotations

import pytest

from src.core.devices.connectivity import NodeConnectivity
from src.mesh.feature_data import ConnectionStatus

pytestmark = pytest.mark.unit


def test_should_retry_offline_survives_backward_wall_clock_jump(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A backward step on the wall clock (epoch) must not break offline retry.

    The connectivity state machine's age math reads ``monotonic()`` (and
    ``duration_since_monotonic``), not ``epoch()``. We drive the monotonic
    timeline forward while pretending the wall clock just stepped backward.

    If age math used epoch, ``epoch() -
    last_poll_attempt`` could be negative after a backward NTP step, and
    ``should_retry_offline`` would silently return ``False``, pinning the node
    OFFLINE until epoch caught up. The monotonic clock keeps ticking and the
    node becomes retry-eligible after the configured timeout.
    """
    # Drive monotonic via a single mutable reference so we can step it forward.
    monotonic_now = [100.0]

    def fake_monotonic() -> float:
        return monotonic_now[0]

    # epoch starts at 1000.0 and JUMPS BACKWARD by 60s mid-test — proving
    # that the connectivity logic does not depend on the wall clock.
    epoch_now = [1000.0]

    def fake_epoch() -> float:
        return epoch_now[0]

    monkeypatch.setattr("src.core.devices.connectivity.monotonic", fake_monotonic)
    monkeypatch.setattr("src.core.devices.connectivity.epoch", fake_epoch)
    monkeypatch.setattr(
        "src.core.devices.connectivity.duration_since_monotonic",
        lambda t0: max(0.0, fake_monotonic() - t0),
    )

    conn = NodeConnectivity(mac="aa:bb:cc:dd:ee:01")

    # Drive the node OFFLINE with one failed poll (max_failed_polls=1). This
    # also stamps last_poll_attempt_monotonic = monotonic_now[0] = 100.0 and
    # last_poll_attempt = epoch_now[0] = 1000.0.
    conn.record_failed_poll(max_failed_polls=1)
    assert conn.status == ConnectionStatus.OFFLINE
    assert conn.last_poll_attempt_monotonic == 100.0
    assert conn.last_poll_attempt == 1000.0

    # Advance MONOTONIC by 30s. Simultaneously, jump EPOCH backward by 60s.
    # On epoch, the age delta would compute as 1000-60 - 1000 = -60
    # and should_retry_offline would return False. On the monotonic clock,
    # only monotonic matters: 130 - 100 = 30 >= 30 -> True.
    monotonic_now[0] = 130.0
    epoch_now[0] = 1000.0 - 60.0  # backward NTP step

    assert conn.should_retry_offline(offline_timeout=30) is True
