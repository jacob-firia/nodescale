# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for DerivedReadModel — fleet-wide answers, computed once per change.

The aggregate endpoints (a pack's KPIs, the dashboard, triage) each reduce the
whole fleet to a handful of numbers. They are rebuilt per request today, which
is why an idle overview page can keep a Raspberry Pi busy: the same fleet is
counted again and again between changes that never came.

This wrapper makes the recompute follow the fleet's version rather than the
request. The version comes from the summary read model, so a derived value can
never be staler than the summaries it was derived from — which is the property
that makes it safe to serve without its own invalidation rules.
"""

from __future__ import annotations

import pytest

from src.core.devices.aggregate.derived_read_model import DerivedReadModel

pytestmark = pytest.mark.unit


class Fleet:
    def __init__(self) -> None:
        self.version = 0
        self.value = 10
        self.computes = 0

    def compute(self) -> int:
        self.computes += 1
        return self.value


def make(fleet: Fleet) -> DerivedReadModel[int]:
    return DerivedReadModel(compute=fleet.compute, version_of=lambda: fleet.version)


def test_computes_on_first_read() -> None:
    fleet = Fleet()
    model = make(fleet)

    assert model.get() == 10
    assert fleet.computes == 1


def test_reuses_the_answer_while_the_fleet_is_unchanged() -> None:
    fleet = Fleet()
    model = make(fleet)

    for _ in range(50):
        assert model.get() == 10

    assert fleet.computes == 1


def test_recomputes_once_after_the_fleet_moves() -> None:
    fleet = Fleet()
    model = make(fleet)
    model.get()

    fleet.value = 20
    fleet.version += 1

    assert model.get() == 20
    assert model.get() == 20
    assert fleet.computes == 2


def test_a_stale_value_is_never_served_after_a_version_bump() -> None:
    """The invariant: the answer always describes the current fleet version."""
    fleet = Fleet()
    model = make(fleet)
    model.get()

    for expected in (11, 12, 13):
        fleet.value = expected
        fleet.version += 1
        assert model.get() == expected


def test_invalidate_forces_one_recompute() -> None:
    """The escape hatch for an input the fleet version does not cover."""
    fleet = Fleet()
    model = make(fleet)
    model.get()

    fleet.value = 99
    model.invalidate()

    assert model.get() == 99
    assert fleet.computes == 2


def test_a_raising_compute_does_not_cache_a_bad_answer() -> None:
    calls = {"n": 0}

    def flaky() -> int:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("registry not ready")
        return 7

    model = DerivedReadModel(compute=flaky, version_of=lambda: 0)

    with pytest.raises(RuntimeError):
        model.get()
    # A failed compute must not leave the model believing it holds version 0's
    # answer — the next read has to try again, or one unlucky request during
    # startup would pin an error for the process's lifetime.
    assert model.get() == 7


def test_stats_expose_the_hit_rate() -> None:
    fleet = Fleet()
    model = make(fleet)
    model.get()
    model.get()
    fleet.version += 1
    model.get()

    assert model.stats() == {"reads": 3, "computes": 2, "hits": 1, "version": 1}


def test_none_is_a_cacheable_answer() -> None:
    """A fleet with none of the devices an aggregate counts legitimately reduces to None."""
    computes = {"n": 0}

    def compute() -> None:
        computes["n"] += 1

    model: DerivedReadModel[None] = DerivedReadModel(compute=compute, version_of=lambda: 0)

    assert model.get() is None
    assert model.get() is None
    assert computes["n"] == 1


# ---------------------------------------------------------------------------
# Composite versions
# ---------------------------------------------------------------------------


def test_a_composite_version_recomputes_when_any_part_moves() -> None:
    """An aggregate rarely depends on the device fleet alone.

    A pack's KPI can read the fleet, the state of a service it runs, and the wall
    clock (a value that moves with the time of day). Keying it on the fleet
    version alone would freeze the clock. The version is therefore any hashable the
    caller composes, not just the summary model's integer.
    """
    parts = {"fleet": 1, "service": "idle", "bucket": 100}
    computes = {"n": 0}

    def compute() -> str:
        computes["n"] += 1
        return f"{parts['fleet']}/{parts['service']}/{parts['bucket']}"

    model = DerivedReadModel(
        compute=compute,
        version_of=lambda: (parts["fleet"], parts["service"], parts["bucket"]),
    )

    assert model.get() == "1/idle/100"
    model.get()
    assert computes["n"] == 1, "nothing moved"

    parts["service"] = "busy"
    assert model.get() == "1/busy/100"

    parts["bucket"] = 101
    assert model.get() == "1/busy/101"

    parts["fleet"] = 2
    assert model.get() == "2/busy/101"

    assert computes["n"] == 4


def test_returning_to_a_previous_version_still_recomputes() -> None:
    """Only the *last* computed version is held, not a history.

    Version equality means "the answer I have is for this version", not "I have
    seen this version before" — so a time bucket that wraps or a service state
    that returns cannot serve an answer built under different circumstances.
    """
    state = {"v": 1}
    seen: list[int] = []

    def compute() -> int:
        seen.append(state["v"])
        return state["v"]

    model = DerivedReadModel(compute=compute, version_of=lambda: state["v"])

    model.get()
    state["v"] = 2
    model.get()
    state["v"] = 1
    model.get()

    assert seen == [1, 2, 1]


def test_a_named_model_counts_its_hits_and_misses_on_the_read_path_meter() -> None:
    """A hit and a miss return the same value, so only a count tells them apart.

    The diagnostics read and the read-path cost tests both rely on these two
    counters; a memo that silently recomputes on every poll shows up as misses
    equal to reads.
    """
    from src.core.shared.read_path_meter import METER

    fleet = Fleet()
    model = DerivedReadModel(compute=fleet.compute, version_of=lambda: fleet.version, name="probe")

    with METER.scope() as counts:
        model.get()
        model.get()
        fleet.version += 1
        model.get()

    assert counts == {"aggregate_miss:probe": 2, "aggregate_hit:probe": 1}


def test_an_unnamed_model_counts_nothing() -> None:
    fleet = Fleet()
    model = make(fleet)

    from src.core.shared.read_path_meter import METER

    with METER.scope() as counts:
        model.get()
        model.get()

    assert counts == {}
