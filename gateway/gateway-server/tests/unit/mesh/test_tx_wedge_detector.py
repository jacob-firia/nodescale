# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: RCP TX-wedge detector (flat TxDuration + fleet-wide poll stall).

The wedge alert requires BOTH signals: TxDuration flat across flat_ticks
consecutive samples AND the poll loop in a fleet-wide stall. Either alone
must never alert. Detection-and-alert only — the detector restarts nothing.
"""

import pytest

from src.mesh.tx_wedge_detector import TxWedgeDetector

pytestmark = pytest.mark.unit


class _Reader:
    """Scripted TxDuration source: pops values; None = unreadable."""

    def __init__(self, values):
        self.values = list(values)

    async def __call__(self):
        return self.values.pop(0) if self.values else None


def _detector(values, *, stalled=True, flat_ticks=3):
    return TxWedgeDetector(
        read_tx_duration=_Reader(values),
        fleet_stalled=lambda: stalled,
        flat_ticks=flat_ticks,
    )


async def _tick(det, n):
    for _ in range(n):
        await det.check_once()


@pytest.mark.asyncio
async def test_flat_value_with_stall_declares_wedge_and_alerts():
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    det = _detector([355254] * 5, stalled=True, flat_ticks=3)

    await _tick(det, 4)  # first sample seeds; 3 flat repeats reach flat_ticks

    assert det.is_wedged() is True
    records = [r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"]
    assert len(records) == 1
    assert records[0]["severity"] == "HIGH"
    assert "wsbrd restart" in records[0]["message"]


@pytest.mark.asyncio
async def test_flat_value_without_stall_never_alerts():
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    det = _detector([355254] * 8, stalled=False, flat_ticks=3)

    await _tick(det, 8)

    assert det.is_wedged() is False
    assert not [r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"]


@pytest.mark.asyncio
async def test_moving_value_never_alerts_and_clears_wedge():
    from src.infrastructure.errors.error_store import init_error_store

    init_error_store(capacity=10)
    det = _detector([100, 100, 100, 100, 250], stalled=True, flat_ticks=3)

    await _tick(det, 4)
    assert det.is_wedged() is True
    await _tick(det, 1)  # TxDuration moved — wedge over
    assert det.is_wedged() is False


@pytest.mark.asyncio
async def test_unreadable_source_is_no_evidence_not_a_wedge():
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    det = _detector([None, None, None, None, None], stalled=True, flat_ticks=3)

    await _tick(det, 5)

    assert det.is_wedged() is False
    assert not [r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"]


@pytest.mark.asyncio
async def test_persistent_wedge_alerts_once_within_realert_interval():
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=20)
    det = _detector([7] * 12, stalled=True, flat_ticks=3)

    await _tick(det, 12)

    records = [r for r in store.get_recent(limit=20) if r["error_code"] == "rcp_tx_wedge"]
    assert len(records) == 1  # throttled by realert_interval_sec


# ---------------------------------------------------------------------------
# recvq precedence: the same two symptoms are also produced by a dead reader
# ---------------------------------------------------------------------------


def _detector_with_reader(values, *, stalled=True, reader_stalled=False, flat_ticks=3):
    return TxWedgeDetector(
        read_tx_duration=_Reader(values),
        fleet_stalled=lambda: stalled,
        reader_stalled=lambda: reader_stalled,
        flat_ticks=flat_ticks,
    )


@pytest.mark.asyncio
async def test_backed_up_recvq_suppresses_the_wedge_alert():
    """A stalled CoAP reader stops the gateway's own transmits, so TxDuration
    goes flat and every poll times out — the exact signature of an RF wedge.
    Alerting here would name a wsbrd restart, a remedy that deauths the fleet
    and deepens the outage.
    """
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    det = _detector_with_reader([355254] * 6, stalled=True, reader_stalled=True, flat_ticks=3)

    await _tick(det, 5)

    assert det.is_wedged() is False, (
        "is_wedged() feeds context-reset forensics; a reset annotated 'TX wedge active' "
        "reads as 'this reset was futile' to whoever debugs it next"
    )
    assert [r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"] == []


@pytest.mark.asyncio
async def test_empty_recvq_still_alerts_a_real_wedge():
    """A real wedge: recvq 0, reader draining fine, radio genuinely
    wedged. The remedy stands and must not be suppressed.
    """
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    det = _detector_with_reader([355254] * 6, stalled=True, reader_stalled=False, flat_ticks=3)

    await _tick(det, 4)

    assert det.is_wedged() is True
    records = [r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"]
    assert len(records) == 1
    assert "wsbrd restart" in records[0]["message"]


@pytest.mark.asyncio
async def test_wedge_alert_resumes_once_the_reader_recovers():
    """Suppression is a live judgement, not a latch: once the queue drains and
    the transmitter is still flat, the RF fault is the remaining explanation.
    """
    from src.infrastructure.errors.error_store import init_error_store

    store = init_error_store(capacity=10)
    reader_dead = {"value": True}
    det = TxWedgeDetector(
        read_tx_duration=_Reader([355254] * 12),
        fleet_stalled=lambda: True,
        reader_stalled=lambda: reader_dead["value"],
        flat_ticks=3,
    )

    await _tick(det, 5)
    assert det.is_wedged() is False

    reader_dead["value"] = False
    await _tick(det, 1)

    assert det.is_wedged() is True
    assert len([r for r in store.get_recent(limit=10) if r["error_code"] == "rcp_tx_wedge"]) == 1
