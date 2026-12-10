# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The PropertySyncManager reads time only through the injectable clock.

Every timestamp the PSM stamps (``queued_at``, ``sent_at``,
``last_drift_detected_at``) must come from ``src.core.shared.clock`` so
tests can drive timeout and backoff behavior deterministically with the
``frozen_clock`` fixture instead of sleeping or pinning config.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from src.core.shared.clock import TestClock


@pytest.mark.unit
def test_queued_at_comes_from_the_injected_clock(frozen_clock: TestClock) -> None:
    manager = PropertySyncManager("AA:BB:CC:DD:EE:FF")

    state = manager.set_desired_property(NODE_SET, "ledA1", True)
    assert state.queued_at == frozen_clock.epoch()
    first_queued_at = state.queued_at
    assert first_queued_at is not None

    frozen_clock.advance(90.0)
    restated = manager.set_desired_property(NODE_SET, "ledA1", False)
    assert restated.queued_at == frozen_clock.epoch()
    assert restated.queued_at == pytest.approx(first_queued_at + 90.0)


@pytest.mark.unit
def test_re_accepting_an_outstanding_target_keeps_its_clock(frozen_clock: TestClock) -> None:
    """Pressing Apply again continues the episode rather than starting one.

    ``queued_at`` is the age an operator reads and the age STUCK is derived
    from. A device that never converges is exactly the one an operator retries,
    so a retry that restarted the clock would hide the fault for as long as
    they kept trying — the reading would reset to zero on every press.
    """
    manager = PropertySyncManager("AA:BB:CC:DD:EE:FF")

    first = manager.set_desired_property(NODE_SET, "ledA1", True)
    started_at = first.queued_at

    frozen_clock.advance(600.0)
    again = manager.set_desired_property(NODE_SET, "ledA1", True)

    assert again.queued_at == started_at, "the retry restarted the clock the stuck check reads"


@pytest.mark.unit
def test_re_accepting_a_settled_target_starts_a_new_clock(frozen_clock: TestClock) -> None:
    """Only an *outstanding* target continues; a settled one is a new episode.

    Carrying the clock across a write that already converged would date the new
    write to whenever the last one happened to be asked for, which for a
    long-lived setting could be arbitrarily far in the past — and would report
    a write that has been outstanding for one poll as hours old.
    """
    manager = PropertySyncManager("AA:BB:CC:DD:EE:FF")

    first = manager.set_desired_property(NODE_SET, "ledA1", True)
    started_at = first.queued_at
    # The returned state is the one the manager holds, so settling it here is
    # the same object the next write will find.
    first.mark_synced()

    frozen_clock.advance(600.0)
    reasked = manager.set_desired_property(NODE_SET, "ledA1", True)

    assert reasked.queued_at == frozen_clock.epoch()
    assert reasked.queued_at != started_at


@pytest.mark.unit
def test_the_sync_event_stream_is_stamped_from_the_injected_clock(
    frozen_clock: TestClock,
) -> None:
    """The audit stream and the sync state must share one clock.

    The PSM does not stamp its own events — it hands them to a SyncEventPort,
    and the adapter stamps them. So a PSM that reads only the injectable clock
    still produces a stream on wall time if the adapter does, and the two
    halves of one episode land in different time bases: ``queued_at`` in
    frozen time, the PROPERTY_SYNCED event that closes it in real time.
    Anything reading the stream for ordering or age then reads noise.
    """
    from src.core.observability.use_cases.device_event_ring import DeviceEventRing
    from src.core.observability.use_cases.event_kind import EventKind, Outcome
    from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
    from src.core.observability.use_cases.sync_event_port_adapter import SyncEventPortAdapter

    ring = DeviceEventRing()
    adapter = SyncEventPortAdapter(ring)

    frozen_clock.advance(1234.0)
    adapter.emit(
        device_id="AA:BB:CC:DD:EE:FF",
        event_kind=EventKind.PROPERTY_SYNCED,
        feature_set=NODE_SET,
        property_name="ledA1",
        value=True,
        previous_value=False,
        source_kind=SourceKind.SYNC,
        source_subsystem=SourceSubsystem.POLL_OBSERVED,
        source_actor=None,
        request_id=None,
        outcome=Outcome.OBSERVED,
    )

    (event,) = ring.get_recent(limit=1)
    assert event.timestamp == frozen_clock.now()


@pytest.mark.unit
@pytest.mark.parametrize(
    "module_path",
    [
        "src.core.devices.use_cases.property_sync_manager",
        # The PSM's own stamping is delegated here, and these two handlers write
        # into the same ring from the poll path — all four have to agree.
        "src.core.observability.use_cases.sync_event_port_adapter",
        "src.core.devices.use_cases.handlers.reported_change_handler",
        "src.core.devices.use_cases.handlers.force_read_event_handler",
    ],
)
def test_no_wall_clock_reads_in_the_sync_path(module_path: str) -> None:
    """Grep-gate: the sync path must not read datetime.now / time.time directly."""
    import importlib
    import inspect

    source = inspect.getsource(importlib.import_module(module_path))
    assert "datetime.now(" not in source
    assert "time.time(" not in source
