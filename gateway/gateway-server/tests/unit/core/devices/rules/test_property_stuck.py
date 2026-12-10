# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""STUCK is a judgment the server makes once, so everything downstream agrees.

These pin the four ways a property can fail to be stuck (not pending, offline,
one-shot, too young) plus the boundary, because the threshold is the part every
consumer inherits and the part an operator argues with.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules.property_stuck import STUCK_POLL_INTERVALS, compute_stuck

POLL = 60.0
# Comfortably past 2 x poll, so a test that is not about the boundary cannot
# accidentally be sitting on it.
OLD = STUCK_POLL_INTERVALS * POLL + 30.0

pytestmark = pytest.mark.unit


def _judge(**overrides):
    kwargs = {
        "is_pending": True,
        "is_online": True,
        "is_persistent": True,
        "seconds_pending": OLD,
        "poll_interval_sec": POLL,
    }
    kwargs.update(overrides)
    return compute_stuck(**kwargs)


class TestItIsStuck:
    def test_an_old_pending_write_to_an_online_device_is_stuck(self) -> None:
        assert _judge() == (True, "timeout")

    def test_a_refused_write_is_stuck_for_a_different_reason(self) -> None:
        """The device answered and declined -- distinguishable from silence."""
        assert _judge(was_refused=True) == (True, "refused")


class TestItIsNotStuck:
    def test_a_converged_property_is_not_stuck(self) -> None:
        assert _judge(is_pending=False) == (False, None)

    def test_an_offline_device_is_never_stuck_no_matter_how_long(self) -> None:
        """It is waiting on the radio, not failing. Red here would be noise."""
        assert _judge(is_online=False, seconds_pending=OLD * 1000) == (False, None)

    def test_a_one_shot_is_never_stuck(self) -> None:
        """A one-shot never rides a second poll, so the question does not apply."""
        assert _judge(is_persistent=False) == (False, None)

    def test_an_unknown_age_is_not_enough_to_judge(self) -> None:
        assert _judge(seconds_pending=None) == (False, None)

    def test_a_refusal_alone_does_not_make_a_young_write_stuck(self) -> None:
        """One refusal is not a verdict -- firmware may accept it next poll."""
        assert _judge(seconds_pending=1.0, was_refused=True) == (False, None)


class TestTheBoundary:
    def test_exactly_at_the_threshold_is_not_yet_stuck(self) -> None:
        assert _judge(seconds_pending=STUCK_POLL_INTERVALS * POLL) == (False, None)

    def test_just_past_the_threshold_is_stuck(self) -> None:
        assert _judge(seconds_pending=STUCK_POLL_INTERVALS * POLL + 0.001) == (True, "timeout")

    def test_the_threshold_scales_with_the_poll_interval(self) -> None:
        """The whole point of storing a multiplier: a 10s poll must trip at 20s.

        A fixed-seconds threshold would still be waiting here, long after the
        device had already been declared offline at 3 failed polls.
        """
        fast_poll = 10.0
        assert _judge(poll_interval_sec=fast_poll, seconds_pending=25.0) == (True, "timeout")
        assert _judge(poll_interval_sec=fast_poll, seconds_pending=15.0) == (False, None)

    def test_a_nonpositive_poll_interval_refuses_to_judge(self) -> None:
        """Rather than comparing every age against a zero threshold."""
        assert _judge(poll_interval_sec=0.0) == (False, None)
        assert _judge(poll_interval_sec=-1.0) == (False, None)


def test_stuck_always_precedes_offline_at_any_poll_rate() -> None:
    """The ordering the operator-facing copy depends on (see the module docstring).

    STUCK trips at 2 poll cycles; a device is called offline after
    MAX_FAILED_POLLS (3) consecutive failures. Both are counted in polls, so the
    gap is exactly one cycle at any rate -- this asserts the property rather
    than the two numbers, so changing either constant fails here loudly.
    """
    from src.mesh.mesh_sweep import MAX_FAILED_POLLS

    assert STUCK_POLL_INTERVALS < MAX_FAILED_POLLS
