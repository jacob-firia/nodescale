# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for SummaryReadModel — the maintained device-summary read model.

The model exists so the list endpoint stops rebuilding a summary for every
device on every request. Its correctness rests on two claims, and there is a
test here for each:

  * what it hands back is byte-identical to what a from-scratch build would
    produce (the parity tests), and
  * a change to any input reaches it (the trigger tests).

A stub builder stands in for ``build_device_summary`` so these stay pure unit
tests: the model is a state-holder and must be exercisable without a store, a
node registry or an alarm registry.
"""

from __future__ import annotations

import pytest

from src.core.devices.aggregate.summary_read_model import SummaryReadModel

pytestmark = pytest.mark.unit


class FakeFleet:
    """A stand-in for the store + registries the real builder reads.

    Holds a mutable per-device payload so a test can 'change an input' and then
    assert whether the model noticed.
    """

    def __init__(self, ids: list[str]) -> None:
        self.payloads = {device_id: {"id": device_id, "rev": 0} for device_id in ids}
        self.build_calls: list[str] = []

    def device_ids(self) -> list[str]:
        return list(self.payloads)

    def build_one(self, device_id: str) -> dict[str, object] | None:
        self.build_calls.append(device_id)
        payload = self.payloads.get(device_id)
        return dict(payload) if payload is not None else None

    def touch(self, device_id: str) -> None:
        self.payloads[device_id]["rev"] += 1  # type: ignore[index]

    def build_all(self) -> list[dict[str, object]]:
        """What the request path does today: rebuild everything, in id order."""
        return [dict(p) for p in self.payloads.values()]


def make_model(fleet: FakeFleet, **kwargs: object) -> SummaryReadModel:
    return SummaryReadModel(
        list_device_ids=fleet.device_ids,
        build_one=fleet.build_one,
        **kwargs,  # type: ignore[arg-type]
    )


# ---------------------------------------------------------------------------
# Parity — the strongest guard
# ---------------------------------------------------------------------------


def test_first_read_matches_a_from_scratch_build() -> None:
    fleet = FakeFleet([f"dev-{i}" for i in range(10)])
    model = make_model(fleet)

    assert model.all_summaries() == fleet.build_all()


def test_stays_in_parity_after_a_targeted_change() -> None:
    fleet = FakeFleet([f"dev-{i}" for i in range(10)])
    model = make_model(fleet)
    model.all_summaries()

    fleet.touch("dev-4")
    model.mark_dirty("dev-4")

    assert model.all_summaries() == fleet.build_all()


def test_parity_at_fleet_scale() -> None:
    """600 devices is the engineering target, and parity has to hold there."""
    fleet = FakeFleet([f"dev-{i}" for i in range(600)])
    model = make_model(fleet)

    assert model.all_summaries() == fleet.build_all()
    assert len(fleet.build_calls) == 600

    fleet.touch("dev-317")
    model.mark_dirty("dev-317")
    fleet.build_calls.clear()

    assert model.all_summaries() == fleet.build_all()
    # The whole point: one changed device costs one build, not six hundred.
    assert fleet.build_calls == ["dev-317"]


# ---------------------------------------------------------------------------
# Rebuild scope
# ---------------------------------------------------------------------------


def test_a_clean_read_builds_nothing() -> None:
    fleet = FakeFleet(["a", "b", "c"])
    model = make_model(fleet)
    model.all_summaries()
    fleet.build_calls.clear()

    model.all_summaries()
    model.all_summaries()

    assert fleet.build_calls == []


def test_repeated_marks_collapse_into_one_rebuild() -> None:
    """A poll sweep marks the same device many times; a read pays once."""
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()
    fleet.build_calls.clear()

    for _ in range(50):
        model.mark_dirty("a")

    model.all_summaries()

    assert fleet.build_calls == ["a"]


def test_mark_all_dirty_rebuilds_the_fleet() -> None:
    fleet = FakeFleet(["a", "b", "c"])
    model = make_model(fleet)
    model.all_summaries()
    fleet.build_calls.clear()

    model.mark_all_dirty()
    model.all_summaries()

    assert sorted(fleet.build_calls) == ["a", "b", "c"]


# ---------------------------------------------------------------------------
# Fleet membership
# ---------------------------------------------------------------------------


def test_a_new_device_appears_without_being_marked() -> None:
    """Nothing marks a device that did not exist to be marked."""
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()

    fleet.payloads["b"] = {"id": "b", "rev": 0}

    assert model.all_summaries() == fleet.build_all()


def test_a_removed_device_leaves_the_list() -> None:
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()

    del fleet.payloads["b"]

    assert model.all_summaries() == fleet.build_all()


def test_evict_drops_a_device_immediately() -> None:
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()

    del fleet.payloads["b"]
    model.evict("b")

    assert [s["id"] for s in model.all_summaries()] == ["a"]


def test_a_builder_returning_none_drops_the_row() -> None:
    """A device that vanished between the id listing and its rebuild."""
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()

    model.mark_dirty("b")
    del fleet.payloads["b"]

    assert [s["id"] for s in model.all_summaries()] == ["a"]


# ---------------------------------------------------------------------------
# Fleet version
# ---------------------------------------------------------------------------


def test_version_starts_at_zero_and_bumps_on_the_first_build() -> None:
    fleet = FakeFleet(["a"])
    model = make_model(fleet)

    assert model.fleet_version == 0
    model.all_summaries()
    assert model.fleet_version == 1


def test_a_rebuild_that_reproduces_every_summary_does_not_move_the_version() -> None:
    """Marked is not changed. Ingest marks a device on every poll whether or not
    its data moved; a version that bumped on the mark moved on every poll, and
    every memo keyed on it missed on every read."""
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version
    fleet.build_calls.clear()

    model.mark_dirty("a")
    model.mark_dirty("b")
    model.all_summaries()

    assert sorted(fleet.build_calls) == ["a", "b"], "both rows were rebuilt"
    assert model.fleet_version == before


def test_a_changed_summary_bumps_the_version_once_per_read() -> None:
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version

    fleet.touch("a")
    fleet.touch("b")
    model.mark_dirty("a")
    model.mark_dirty("b")
    model.all_summaries()

    assert model.fleet_version == before + 1


def test_a_mark_for_a_device_outside_the_fleet_changes_nothing() -> None:
    """A trigger that hears about every device (a cache change listener) may
    mark one this model does not list; that is not a membership change."""
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version
    fleet.build_calls.clear()

    model.mark_dirty("not-listed")
    model.all_summaries()

    assert model.fleet_version == before
    assert fleet.build_calls == []


def test_version_does_not_move_on_a_clean_read() -> None:
    """The version is a change token: an unchanged fleet must keep its value."""
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version

    model.all_summaries()

    assert model.fleet_version == before


def test_version_bumps_when_membership_changes_alone() -> None:
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version

    fleet.payloads["b"] = {"id": "b", "rev": 0}
    model.all_summaries()

    assert model.fleet_version == before + 1


# ---------------------------------------------------------------------------
# The staleness backstop
# ---------------------------------------------------------------------------


def test_a_missed_trigger_is_bounded_by_the_sweep() -> None:
    """The safety valve: an input nothing marks is stale, not stale forever.

    Not every input to a device summary has a push trigger today — live write
    sync state is read straight from the commands manager, which reports no
    events. Rather than pretend the trigger set is complete, the model
    self-invalidates on an interval, so the worst case for an unmapped input is
    that interval rather than the process's lifetime.
    """
    clock = [1_000.0]
    fleet = FakeFleet(["a"])
    model = make_model(fleet, max_stale_seconds=30.0, monotonic=lambda: clock[0])
    model.all_summaries()
    fleet.build_calls.clear()

    # Changed with nothing to mark it — the case the backstop exists for.
    fleet.touch("a")

    clock[0] += 29.0
    assert model.all_summaries()[0]["rev"] == 0, "not due yet"

    clock[0] += 2.0
    assert model.all_summaries()[0]["rev"] == 1
    assert fleet.build_calls == ["a"]


def test_the_backstop_rebuilds_only_rows_older_than_its_bound() -> None:
    """A row the poll path keeps refreshing never reaches the bound, so the
    backstop costs the rows of silent devices, not the whole fleet at once."""
    clock = [1_000.0]
    fleet = FakeFleet(["polled", "silent"])
    model = make_model(fleet, max_stale_seconds=30.0, monotonic=lambda: clock[0])
    model.all_summaries()

    for _ in range(4):
        clock[0] += 10.0
        model.refresh("polled")
    fleet.build_calls.clear()
    model.all_summaries()

    assert fleet.build_calls == ["silent"]


def test_the_sweep_is_off_by_default() -> None:
    clock = [0.0]
    fleet = FakeFleet(["a"])
    model = make_model(fleet, monotonic=lambda: clock[0])
    model.all_summaries()
    fleet.build_calls.clear()

    clock[0] += 86_400.0
    model.all_summaries()

    assert fleet.build_calls == []


# ---------------------------------------------------------------------------
# Refresh — the poll path rebuilds its device's row on the write path
# ---------------------------------------------------------------------------


def test_refresh_rebuilds_one_row_and_leaves_the_read_nothing_to_do() -> None:
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()
    fleet.touch("a")
    model.mark_dirty("a")
    fleet.build_calls.clear()

    model.refresh("a")
    summaries = model.all_summaries()

    assert fleet.build_calls == ["a"], "built once, by the refresh, not again by the read"
    assert summaries == fleet.build_all()


def test_refresh_moves_the_version_only_when_the_row_changed() -> None:
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version

    model.refresh("a")
    assert model.fleet_version == before

    fleet.touch("a")
    model.refresh("a")
    assert model.fleet_version == before + 1


def test_refresh_leaves_a_device_the_model_does_not_hold_to_the_next_read() -> None:
    fleet = FakeFleet(["a"])
    model = make_model(fleet)
    model.all_summaries()
    fleet.payloads["b"] = {"id": "b", "rev": 0}
    fleet.build_calls.clear()

    model.refresh("b")
    assert fleet.build_calls == []

    assert model.all_summaries() == fleet.build_all()
    assert fleet.build_calls == ["b"]


def test_refresh_drops_a_row_whose_device_is_gone() -> None:
    fleet = FakeFleet(["a", "b"])
    model = make_model(fleet)
    model.all_summaries()
    before = model.fleet_version
    del fleet.payloads["b"]

    model.refresh("b")

    assert model.all_summaries() == fleet.build_all()
    assert model.fleet_version == before + 1


# ---------------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------------


def test_stats_report_what_the_model_saved() -> None:
    fleet = FakeFleet([f"dev-{i}" for i in range(100)])
    model = make_model(fleet)
    model.all_summaries()

    fleet.touch("dev-1")
    model.mark_dirty("dev-1")
    model.all_summaries()
    model.all_summaries()

    stats = model.stats()
    assert stats["devices"] == 100
    assert stats["reads"] == 3
    assert stats["clean_reads"] == 1
    assert stats["builds"] == 101
    assert stats["fleet_version"] == 2


# ---------------------------------------------------------------------------
# Settling — version readers that never call all_summaries()
# ---------------------------------------------------------------------------


def test_settle_advances_version_without_a_list_read() -> None:
    """A version reader must see a dirty fleet as changed.

    The fleet aggregates key their memos on ``fleet_version`` alone -- they
    never call ``all_summaries()``. If only a list read can drain the dirty
    set, an alarm that fires between list requests leaves the triage memo
    serving the old answer indefinitely.
    """
    fleet = FakeFleet(["dev-0", "dev-1"])
    model = make_model(fleet)
    model.all_summaries()
    v0 = model.fleet_version

    fleet.touch("dev-0")
    model.mark_dirty("dev-0")
    model.settle()

    assert model.fleet_version > v0


def test_settle_costs_nothing_when_clean() -> None:
    fleet = FakeFleet(["dev-0"])
    model = make_model(fleet)
    model.all_summaries()
    v0 = model.fleet_version
    builds = len(fleet.build_calls)

    model.settle()

    assert model.fleet_version == v0
    assert len(fleet.build_calls) == builds


def test_settle_keeps_list_parity() -> None:
    fleet = FakeFleet(["dev-0", "dev-1"])
    model = make_model(fleet)
    model.all_summaries()

    fleet.touch("dev-1")
    model.mark_dirty("dev-1")
    model.settle()

    assert model.all_summaries() == fleet.build_all()
