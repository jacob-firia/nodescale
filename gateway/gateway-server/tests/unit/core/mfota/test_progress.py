# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Campaign progress rules: buckets, gains, stalls, depth tiers and the stop sentence."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from src.core.firmware.constants import FwOtaError, FwOtaState
from src.core.mfota.entities import NodeFacts
from src.core.mfota.rules import progress

pytestmark = pytest.mark.unit

V = "7.1"


def _applied(wp: str = "wp") -> NodeFacts:
    """After the apply rollout: rebooted into the target, goal rewritten to +v, nothing armed."""
    return _running(_node(wp, goal=7.1, pct=0, state=FwOtaState.IDLE), main=7.1)


def _running(node: NodeFacts, **versions: float) -> NodeFacts:
    """The node with these targets' running versions."""
    return replace(node, versions={**node.versions, **versions})


def _node(wp: str = "wp", *, goal: float | None = -7.1, pct: int | None = 0, state: int | None = 1, armed=None,
          depth: int | None = None, last_seen: datetime | None = None) -> NodeFacts:  # fmt: skip
    return NodeFacts(
        node_id=wp,
        name=wp,
        device_type="env_sensor",
        online=True,
        last_seen=last_seen,
        goal=goal,
        pct=pct,
        state=state,
        error=None,
        armed=armed,
        processor="main",
        versions={"main": 7.0, "coproc": 2.0},
        depth=depth,
    )


class TestBucket:
    @pytest.mark.parametrize(
        ("node", "expected"),
        [
            (_node(goal=0.0), "pending"),
            (_node(goal=-7.0), "pending"),  # enrolled for another image
            (_node(goal=None), "pending"),
            (_node(pct=0), "silent"),
            (_node(pct=12), "low"),
            (_node(pct=50), "mid"),
            (_node(pct=99), "high"),
            (_node(pct=40, state=FwOtaState.ERROR), "error"),
            (_node(pct=100, state=FwOtaState.ARMED, armed=7.1), "staged"),
            (_applied(), "applied"),
        ],
    )
    def test_bucket(self, node: NodeFacts, expected: str) -> None:
        assert progress.bucket(node, V) == expected

    def test_armed_with_another_version_is_not_staged(self) -> None:
        assert progress.bucket(_node(pct=99, state=FwOtaState.ARMED, armed=7.0), V) == "high"

    def test_staged_survives_the_apply_rollout_rewriting_the_goal(self) -> None:
        assert progress.bucket(_node(goal=7.1, state=FwOtaState.ARMED, armed=7.1), V) == "staged"

    def test_counts(self) -> None:
        counts = progress.bucket_counts([_node(pct=0), _node(pct=60), _node(pct=60), _node(goal=0.0)], V)
        assert (counts.silent, counts.mid, counts.pending, counts.staged) == (1, 2, 1, 0)


class TestStateLabel:
    @pytest.mark.parametrize(
        ("node", "expected"),
        [
            (_node(pct=12), "Receiving"),
            (_node(pct=0, state=FwOtaState.IDLE), "Enrolled, not receiving"),
            (_node(goal=0.0), "Enrollment pending"),
            (_node(goal=7.1, state=FwOtaState.ARMED, armed=7.1), "Staged"),
            (_node(state=FwOtaState.COMMITTING), "Applying"),
            (_node(state=None), "Unknown"),
            (_applied(), "Running v7.1"),
        ],
    )
    def test_says_what_the_receiver_is_doing(self, node: NodeFacts, expected: str) -> None:
        assert progress.state_label(node, V) == expected

    def test_names_the_error(self) -> None:
        node = replace(_node(state=FwOtaState.ERROR), error=FwOtaError.SLOT_BUSY)
        assert progress.state_label(node, V) == "Error: slot busy"
        assert progress.state_label(replace(node, error=99), V) == "Error: code 99"


class TestApplied:
    def test_an_applied_node_holds_the_whole_image(self) -> None:
        assert progress.pct_held(_applied(), V) == 100
        assert progress.fleet_fraction([_applied(), _node(pct=50)], V) == pytest.approx(0.75)

    def test_an_enrolled_node_already_running_the_version_shows_its_reception(self) -> None:
        node = _running(_node(pct=18, state=FwOtaState.DOWNLOADING), main=7.1)
        assert progress.bucket(node, V) == "low"
        assert progress.pct_held(node, V) == 18
        assert progress.state_label(node, V) == "Receiving"
        assert progress.bucket(replace(node, state=FwOtaState.ARMED, armed=7.1), V) == "staged"

    def test_an_applied_node_is_never_stalled(self) -> None:
        assert progress.stalled([_applied("a"), _node("b", pct=10)], V, [], 1) == ["b"]

    def test_outcome_summary(self) -> None:
        counts = progress.bucket_counts([_applied("a"), _node("b", pct=100, state=FwOtaState.ARMED, armed=7.1),
                                         _node("c", pct=40)], V)  # fmt: skip
        assert progress.outcome_summary(counts, enrolled=3, passes=1, version=V) == (
            "Stopped after 1 pass: 1 of 3 running 7.1; 1 staged, waiting to apply; 1 did not stage."
        )
        assert progress.outcome_summary(counts, enrolled=3, passes=2, version=V).startswith("Stopped after 2 passes")


class TestHeld:
    def test_pct_is_capped_at_99_until_staged(self) -> None:
        assert progress.pct_held(_node(pct=100), V) == 99
        assert progress.pct_held(_node(state=FwOtaState.ARMED, armed=7.1, pct=100), V) == 100

    def test_unenrolled_node_holds_nothing_of_this_image(self) -> None:
        assert progress.pct_held(_node(goal=0.0, pct=80), V) == 0

    def test_fleet_fraction(self) -> None:
        nodes = [_node(pct=50), _node(state=FwOtaState.ARMED, armed=7.1)]
        assert progress.fleet_fraction(nodes, V) == pytest.approx(0.75)
        assert progress.fleet_fraction([], V) == 0.0


class TestGainsAndStalls:
    def test_gainers_compare_against_the_pass_start(self) -> None:
        nodes = [_node("a", pct=40), _node("b", pct=20), _node("c", pct=10)]
        assert progress.gainers(nodes, V, {"a": 30, "b": 20}) == ["a", "c"]

    def test_nothing_is_stalled_before_the_first_pass_ends(self) -> None:
        assert progress.stalled([_node("a")], V, [], passes_completed=0) == []

    def test_stalled_excludes_staged_and_gainers(self) -> None:
        nodes = [_node("a", pct=10), _node("b", pct=30), _node("c", state=FwOtaState.ARMED, armed=7.1)]
        assert progress.stalled(nodes, V, ["b"], passes_completed=1) == ["a"]


def test_depth_tiers_are_ordered_with_unknown_last() -> None:
    nodes = [_node(depth=1, pct=40), _node(depth=0, pct=90), _node(depth=1, pct=60), _node(depth=None)]
    tiers = progress.depth_tiers(nodes, V)
    assert [(t.depth, t.nodes, t.median_pct) for t in tiers] == [(0, 1, 90.0), (1, 2, 50.0), (None, 1, 0.0)]


def test_oldest_report() -> None:
    t = datetime(2026, 9, 24, tzinfo=UTC)
    nodes = [_node(last_seen=t - timedelta(seconds=30)), _node(last_seen=t - timedelta(seconds=140)), _node()]
    assert progress.oldest_report_s(nodes, t) == 140
    assert progress.oldest_report_s([_node()], t) is None


class TestStopSummary:
    def test_first_pass(self) -> None:
        assert (
            progress.stop_summary(staged_by_pass=[], gaining=0, stalled_count=0) == "The first pass is still running."
        )

    def test_names_the_last_pass_increment(self) -> None:
        assert (
            progress.stop_summary(staged_by_pass=[10, 25], gaining=1, stalled_count=3)
            == "The last pass staged 15; 1 is still gaining; 3 are stalled."
        )


class TestCoproc:
    """A coproc campaign reads fwCoproc*: no armed-version property, so ARMED speaks for |fwCoprocSet|."""

    @staticmethod
    def _coproc(
        *, goal: float | None = -2.1, state: int | None = FwOtaState.ARMED, coproc_cur: float = 2.0
    ) -> NodeFacts:
        return _running(
            replace(_node(goal=goal, pct=100, state=state), processor="coproc"), coproc=coproc_cur, main=7.3
        )

    def test_armed_for_the_enrolled_version_is_staged(self) -> None:
        assert progress.bucket(self._coproc(), "2.1") == "staged"

    def test_armed_stays_staged_once_the_apply_rollout_writes_plus_v(self) -> None:
        assert progress.is_staged(self._coproc(goal=2.1), "2.1")

    def test_armed_for_another_enrollment_is_not_staged(self) -> None:
        assert not progress.is_staged(self._coproc(goal=-2.2), "2.1")

    def test_applied_reads_the_coproc_version_not_the_main_one(self) -> None:
        applied = self._coproc(goal=2.1, state=FwOtaState.IDLE, coproc_cur=2.1)
        assert progress.bucket(applied, "2.1") == "applied"
        assert progress.bucket(_running(applied, main=2.1, coproc=2.0), "2.1") != "applied"
