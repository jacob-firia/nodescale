# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A mesh's poll cycle can be read while it is running.

The gateway already snapshotted every node's response count at the top of each
sweep and compared it at the bottom, but the snapshot was a local variable --
the number existed for one log line and was unreachable from anywhere else. A
header panel that wants to show "38 of 102 have answered" needs that same
number, mid-cycle, and needs it to land on exactly the value the cycle's
history entry keeps.

So the tally has one definition, called from both places. These tests pin that
agreement rather than trusting it to two pieces of code that happen to look
alike today.
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.node_domain import Node, NodeRegistry
from src.mesh.gateway import MeshGateway
from src.mesh.mesh_sweep import DEFAULT_MESH_ID, MeshSweep, PollCycle

pytestmark = pytest.mark.unit


def _gateway() -> MeshGateway:
    return MeshGateway(rpc=MagicMock(), udp_rpc=MagicMock(), node_stuck_monitor=MagicMock())


def _sweep(gw: MeshGateway) -> MeshSweep:
    return gw.sweeps[DEFAULT_MESH_ID]


def _status(gw: MeshGateway) -> PollCycle:
    return gw.poll_status(DEFAULT_MESH_ID)


def _tally(gw: MeshGateway, nodes, pre) -> tuple[int, int, int]:
    return MeshSweep.tally(nodes, pre, gw._is_poll_suppressed)


def _end_cycle(gw: MeshGateway, nodes, pre) -> None:
    _sweep(gw).end_cycle(nodes, pre, gw._is_poll_suppressed)


def _open_cycle(gw: MeshGateway, nodes, pre, started_at: float = 1000.0) -> None:
    """A cycle in progress over ``nodes``, measured from ``pre``."""
    sweep = _sweep(gw)
    sweep.cycle_started_at = started_at
    sweep.cycle_nodes = nodes
    sweep.cycle_pre_counts = pre


def _twin(mac: str, response_count: int = 0):
    twin = MagicMock()
    twin.mac = mac
    twin.response_count = response_count
    twin.mesh_id = DEFAULT_MESH_ID
    return twin


class TestCycleTally:
    """`MeshSweep.tally` -- the one definition of "responded this cycle"."""

    def test_nothing_has_answered_yet(self) -> None:
        gw = _gateway()
        nodes = [_twin("A", 5), _twin("B", 5)]
        pre = {"A": 5, "B": 5}

        assert _tally(gw, nodes, pre) == (0, 2, 0)

    def test_some_have_answered(self) -> None:
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 5), _twin("C", 9)]
        pre = {"A": 5, "B": 5, "C": 8}

        replied, counted, suppressed = _tally(gw, nodes, pre)
        assert (replied, counted, suppressed) == (2, 3, 0)

    def test_every_node_has_answered(self) -> None:
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 6)]
        pre = {"A": 5, "B": 5}

        assert _tally(gw, nodes, pre) == (2, 2, 0)

    def test_a_node_that_answered_twice_counts_once(self) -> None:
        """A re-registration can bump the counter by more than one.

        The question is "did this device answer", not "how many times" -- a node
        that answered three times must not make the fleet look bigger than it is,
        because `replies` would then be able to exceed `targets`.
        """
        gw = _gateway()
        nodes = [_twin("A", 8), _twin("B", 5)]
        pre = {"A": 5, "B": 5}

        replied, counted, _ = _tally(gw, nodes, pre)
        assert replied == 1
        assert replied <= counted

    def test_a_node_missing_from_the_snapshot_is_treated_as_having_answered(self) -> None:
        """A node that joined mid-sweep has no pre-count; any response counts.

        `pre_counts.get(mac, 0)` is the existing behaviour and is the right one:
        a node registered after the snapshot really did answer this cycle.
        """
        gw = _gateway()
        nodes = [_twin("LATE", 1)]

        assert _tally(gw, nodes, {}) == (1, 1, 0)

    def test_suppressed_nodes_leave_both_halves(self) -> None:
        """An expected-reboot node is polled but is not evidence either way.

        Counted in the denominator, a fleet-wide firmware update would read as a
        fleet-wide outage -- which is the defect the stall counter already
        avoids, and the live read has to avoid it the same way or the two
        numbers diverge exactly when it matters most.
        """
        gw = _gateway()
        registry = NodeRegistry()
        rebooting = Node("B")
        rebooting.mark_expected_down(time.time() + 300, "operator_reboot")
        registry._nodes["B"] = rebooting
        gw.set_node_registry(registry)

        nodes = [_twin("A", 6), _twin("B", 5)]
        pre = {"A": 5, "B": 5}

        assert _tally(gw, nodes, pre) == (1, 1, 1)


class TestPollStatus:
    """The snapshot a reader gets, including what it refuses to guess."""

    def test_before_the_first_sweep_nothing_is_claimed(self) -> None:
        """Zero targets is "nothing was asked", which is not "nothing answered"."""
        status = _status(_gateway())

        assert status.started_at is None
        assert status.next_cycle_at is None
        assert status.replies == 0
        assert status.targets == 0

    def test_no_measured_period_means_no_countdown(self) -> None:
        """A predicted start with nothing to predict from would be a fabrication."""
        gw = _gateway()
        _open_cycle(gw, [_twin("A", 5)], {"A": 5})
        # No history and no registered nodes -> the period is unknown.

        status = _status(gw)
        assert status.period_sec is None
        assert status.next_cycle_at is None
        assert status.targets == 1

    def test_the_next_cycle_starts_one_period_after_this_one_did(self) -> None:
        """Period is interval + sweep duration -- exactly the start-to-start gap."""
        gw = _gateway()
        _sweep(gw).poll_cycle_history.append({"ts": 1000.0})
        _sweep(gw).poll_cycle_history.append({"ts": 1050.0})
        _sweep(gw).poll_cycle_history.append({"ts": 1100.0})
        _sweep(gw).poll_cycle_history.append({"ts": 1150.0})
        _sweep(gw).cycle_started_at = 1150.0

        status = _status(gw)
        assert status.period_sec == pytest.approx(50.0)
        assert status.next_cycle_at == pytest.approx(1200.0)

    def test_in_progress_tracks_the_sweep_not_the_numbers(self) -> None:
        """6/9 mid-sweep and 6/9 after a short cycle are identical integers.

        The flag is the only field that separates them, so it must come from
        the cycle bookkeeping (`cycle_started_at`/`cycle_complete`) and not
        from any comparison of counts.
        """
        gw = _gateway()

        # Before the first sweep of the gateway's life: nothing is running.
        assert _status(gw).in_progress is False

        # A sweep starts: stamped before the first poll goes out.
        _open_cycle(gw, [_twin("A", 5)], {"A": 5})
        assert _status(gw).in_progress is True

        # The tally freezes: between sweeps, even though the same counts stand.
        _sweep(gw).cycle_final = (1, 1)
        _sweep(gw).cycle_complete = True
        assert _status(gw).in_progress is False

    def test_the_count_climbs_as_nodes_answer(self) -> None:
        gw = _gateway()
        a, b = _twin("A", 5), _twin("B", 5)
        _open_cycle(gw, [a, b], {"A": 5, "B": 5})

        assert _status(gw).replies == 0
        a.response_count = 6
        assert _status(gw).replies == 1
        b.response_count = 6
        assert _status(gw).replies == 2


class TestLiveAndRecordedAgree:
    """The invariant the whole design rests on."""

    def test_the_live_count_equals_what_the_cycle_records(self) -> None:
        """Read at the instant the cycle ends, the two must be the same number.

        Not a tautology worth skipping: the recorded value comes from
        `MeshSweep.end_cycle` writing a history entry, the live value
        from `MeshSweep.poll_status` reading sweep state. They agree only because
        both route through `MeshSweep.tally`, and this is what fails if someone
        later gives either one its own derivation.
        """
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 5), _twin("C", 7)]
        pre = {"A": 5, "B": 5, "C": 5}
        _open_cycle(gw, nodes, pre)

        live = _status(gw)
        _end_cycle(gw, nodes, pre)
        recorded = _sweep(gw).poll_cycle_history.get_all()[-1]

        assert live.replies == recorded["successes"]
        assert live.targets == recorded["polled"]

    def test_they_agree_when_the_whole_fleet_is_silent(self) -> None:
        gw = _gateway()
        nodes = [_twin("A", 5), _twin("B", 5)]
        pre = {"A": 5, "B": 5}
        _open_cycle(gw, nodes, pre)

        live = _status(gw)
        _end_cycle(gw, nodes, pre)
        recorded = _sweep(gw).poll_cycle_history.get_all()[-1]

        assert live.replies == recorded["successes"] == 0
        assert live.targets == recorded["polled"] == 2

    def test_a_reply_after_the_cycle_ends_is_not_credited_backwards(self) -> None:
        """An expedited poll must not inflate a cycle that was already counted.

        Saving a stored setting triggers an immediate poll of that one node,
        outside the sweep. Recomputing the tally on every read would see that
        node's response count rise and add it to the finished cycle -- so the
        panel would show 3/3 where the history entry recorded 2/3, and the two
        readers of one cycle would disagree by however many writes an operator
        happened to make. The tally is frozen at cycle end instead; the reply
        counts toward the next cycle, which is when it actually arrived.
        """
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 6), _twin("C", 5)]
        pre = {"A": 5, "B": 5, "C": 5}
        _open_cycle(gw, nodes, pre)
        _end_cycle(gw, nodes, pre)
        recorded = _sweep(gw).poll_cycle_history.get_all()[-1]

        # C answers out of band, after the cycle closed.
        nodes[2].response_count = 6

        live = _status(gw)
        assert live.replies == recorded["successes"] == 2
        assert live.targets == recorded["polled"] == 3

    def test_a_new_sweep_unfreezes_the_tally(self) -> None:
        """The freeze is per cycle, not permanent -- the next sweep counts live."""
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 5)]
        pre = {"A": 5, "B": 5}
        _open_cycle(gw, nodes, pre)
        _end_cycle(gw, nodes, pre)
        assert _status(gw).replies == 1

        # A fresh sweep clears the freeze the way `poll_mesh_once` does.
        _sweep(gw).begin_cycle(nodes)
        assert _status(gw).replies == 0

        nodes[1].response_count = 6
        assert _status(gw).replies == 1

    def test_a_running_sweep_still_reports_the_last_finished_cycle(self) -> None:
        """The grading number must not collapse while a sweep is in flight.

        Say the loop sleeps 20 s and then walks 100 nodes in about
        30 s. If a colour were taken from the live count, a fully healthy site
        would show under 60% for roughly the first 18 s of every 50 -- red for
        about a third of all time, on a fleet with nothing wrong with it. The
        completed pair is what a threshold reads, and it stays put.
        """
        gw = _gateway()
        nodes = [_twin("A", 6), _twin("B", 6), _twin("C", 6)]
        pre = {"A": 5, "B": 5, "C": 5}
        _open_cycle(gw, nodes, pre)
        _end_cycle(gw, nodes, pre)

        # A new sweep opens: live count back to zero, nothing has answered yet.
        _sweep(gw).begin_cycle(nodes)

        status = _status(gw)
        assert (status.replies, status.targets) == (0, 3)
        assert (status.completed_replies, status.completed_targets) == (3, 3)

    def test_before_any_cycle_finishes_there_is_nothing_to_grade(self) -> None:
        """Zero targets, not zero replies over a real denominator.

        A reader that grades 0/0 has to decide it means "unknown" rather than
        "everything is missing", and it can only do that if the denominator is
        honest about there being no measurement yet.
        """
        gw = _gateway()
        status = _status(gw)
        assert (status.completed_replies, status.completed_targets) == (0, 0)


class TestPollAllOncePublishesTheCycle:
    """The sweep stamps its cycle before the first poll goes out."""

    @pytest.mark.asyncio
    async def test_a_reader_arriving_mid_sweep_sees_this_cycle(self) -> None:
        """Assigned before `gather`, so the snapshot is never one cycle stale."""
        from src.mesh import ConnectionStatus

        gw = _gateway()
        twin = MagicMock()
        twin.mac = "A"
        twin.status = ConnectionStatus.ONLINE
        twin.response_count = 5
        twin.needs_full_read = False
        twin.fget_on_cooldown = MagicMock(return_value=False)
        twin.poll_lock = asyncio.Lock()
        twin.mesh_id = DEFAULT_MESH_ID
        gw.registered_nodes["A"] = twin

        seen: dict[str, object] = {}

        async def _capture(node_twin, **_kwargs):
            # Stands in for the radio: records what a reader would see while
            # the sweep is still in flight.
            status = _status(gw)
            seen["started_at"] = status.started_at
            seen["targets"] = status.targets
            node_twin.response_count += 1

        gw.poll_node = AsyncMock(side_effect=_capture)

        await gw.poll_all_once()

        assert seen["started_at"] is not None
        assert seen["targets"] == 1
        # And the cycle stands after the sweep, for the countdown to count from.
        assert _status(gw).replies == 1
