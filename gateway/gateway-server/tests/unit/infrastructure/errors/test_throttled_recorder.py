# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ThrottledRecorder: one record per key per interval, a bounded key table."""

import pytest

from src.infrastructure.errors.throttled_recorder import ThrottledRecorder

pytestmark = pytest.mark.unit


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_first_occurrence_is_admitted_and_repeats_wait_for_the_interval() -> None:
    clock = _Clock()
    recorder: ThrottledRecorder[str] = ThrottledRecorder(interval=300, max_keys=8, clock=clock)

    assert recorder.admit("a") is True
    clock.now += 299
    assert recorder.admit("a") is False
    clock.now += 1
    assert recorder.admit("a") is True


def test_keys_are_throttled_independently() -> None:
    clock = _Clock()
    recorder: ThrottledRecorder[tuple[str, str]] = ThrottledRecorder(interval=300, max_keys=8, clock=clock)

    assert recorder.admit(("node-1", "pwr.vbat")) is True
    assert recorder.admit(("node-1", "pwr.ibat")) is True
    assert recorder.admit(("node-2", "pwr.vbat")) is True
    assert recorder.admit(("node-1", "pwr.vbat")) is False


def test_the_key_table_never_grows_past_the_cap() -> None:
    clock = _Clock()
    recorder: ThrottledRecorder[str] = ThrottledRecorder(interval=300, max_keys=3, clock=clock)

    for i in range(100):
        clock.now += 1
        assert recorder.admit(f"sender-{i}") is True
        assert len(recorder) <= 3

    assert len(recorder) == 3


def test_at_the_cap_the_key_recorded_longest_ago_is_forgotten() -> None:
    clock = _Clock()
    recorder: ThrottledRecorder[str] = ThrottledRecorder(interval=300, max_keys=2, clock=clock)

    recorder.admit("old")
    clock.now += 1
    recorder.admit("newer")
    clock.now += 1
    recorder.admit("newest")  # over the cap: "old" goes

    assert recorder.admit("newer") is False  # still remembered, still inside its interval
    assert recorder.admit("old") is True  # forgotten, so recorded again at once


def test_forget_lets_the_next_occurrence_through() -> None:
    clock = _Clock()
    recorder: ThrottledRecorder[str] = ThrottledRecorder(interval=300, max_keys=8, clock=clock)

    recorder.admit("node-1")
    recorder.forget("node-1")
    recorder.forget("never-seen")

    assert recorder.admit("node-1") is True


def test_a_cap_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="max_keys"):
        ThrottledRecorder(interval=300, max_keys=0)
