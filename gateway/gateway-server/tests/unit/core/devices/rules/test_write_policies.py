# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's write policy: the riders a write carries, and the fleet writes it refuses."""

from __future__ import annotations

import pytest

from src.core.devices.rules.write_policies import WritePolicies, WritePolicy

pytestmark = pytest.mark.unit

_PROBE = WritePolicy(
    riders={"mode": {"hold": 0, "level": 5}},
    fleet_refusals={"mode": "composed with hold"},
)


def _installed(**policies: WritePolicy) -> WritePolicies:
    registry = WritePolicies()
    registry.install(policies.items())
    return registry


def test_a_write_of_a_rider_s_property_carries_the_rider() -> None:
    registry = _installed(probe=_PROBE)

    assert registry.with_riders({"probe": {"mode": 1}}) == {"probe": {"mode": 1, "hold": 0, "level": 5}}
    assert registry.riders("probe", "mode") == {"hold": 0, "level": 5}


def test_a_rider_the_write_names_keeps_the_write_s_value() -> None:
    registry = _installed(probe=_PROBE)

    assert registry.with_riders({"probe": {"mode": 1, "hold": 99}}) == {"probe": {"mode": 1, "hold": 99, "level": 5}}


def test_other_properties_and_sets_are_left_alone() -> None:
    registry = _installed(probe=_PROBE)

    batch = {"probe": {"level": 3}, "other": {"mode": 1}}
    assert registry.with_riders(batch) == batch
    assert registry.riders("other", "mode") == {}


def test_the_fleet_refusal_is_the_pack_s_reason() -> None:
    registry = _installed(probe=_PROBE)

    assert registry.fleet_refusal("probe", "mode") == "composed with hold"
    assert registry.fleet_refusal("probe", "level") is None
    assert registry.fleet_refusal("other", "mode") is None


def test_optimistic_writes_are_every_set_s_listed_properties() -> None:
    registry = _installed(
        probe=WritePolicy(optimistic=frozenset({"mode", "level"})),
        other=WritePolicy(optimistic=frozenset({"mode"})),
        quiet=WritePolicy(riders={"mode": {"hold": 0}}),
    )

    assert registry.optimistic_writes() == {("probe", "mode"), ("probe", "level"), ("other", "mode")}
    registry.reset()
    assert registry.optimistic_writes() == frozenset()


def test_two_policies_for_one_set_refuse_to_install() -> None:
    registry = _installed(probe=_PROBE)

    with pytest.raises(ValueError, match="probe"):
        registry.install([("probe", _PROBE), ("probe", WritePolicy())])
    # The refused install leaves the last good one in place.
    assert registry.fleet_refusal("probe", "mode") == "composed with hold"


def test_install_replaces_and_reset_empties() -> None:
    registry = _installed(probe=_PROBE)

    registry.install([("other", WritePolicy(fleet_refusals={"x": "no"}))])
    assert registry.fleet_refusal("probe", "mode") is None
    assert registry.fleet_refusal("other", "x") == "no"

    registry.reset()
    assert registry.fleet_refusal("other", "x") is None


def test_a_node_without_the_app_set_is_refused_only_the_listed_value_with_its_reason() -> None:
    registry = _installed(probe=WritePolicy(requires_app_set={"mode": {4: "needs the app set"}}))

    rest, refused = registry.split_requires_app_set(
        {"probe": {"mode": 4, "level": 3}, "other": {"mode": 4}}, has_app_set=False
    )

    assert rest == {"probe": {"level": 3}, "other": {"mode": 4}}
    assert refused == {"probe": {"mode": "needs the app set"}}
    assert registry.split_requires_app_set({"probe": {"mode": 1}}, has_app_set=False) == ({"probe": {"mode": 1}}, {})


def test_a_set_left_empty_by_the_refusal_is_dropped() -> None:
    registry = _installed(probe=WritePolicy(requires_app_set={"mode": {4: "needs the app set"}}))

    assert registry.split_requires_app_set({"probe": {"mode": 4}}, has_app_set=False) == (
        {},
        {"probe": {"mode": "needs the app set"}},
    )


def test_a_node_with_the_app_set_is_sent_the_whole_batch() -> None:
    registry = _installed(probe=WritePolicy(requires_app_set={"mode": {4: "needs the app set"}}))

    assert registry.split_requires_app_set({"probe": {"mode": 4}}, has_app_set=True) == ({"probe": {"mode": 4}}, {})
