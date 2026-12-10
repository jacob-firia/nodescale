# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A learned set's alarm block, read into what the alarm engine needs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import pytest

from src.core.alarms.learned_alarms import (
    APP_ALARM_TYPE,
    SEVERITY_TIERS,
    LearnedAlarmRegistry,
    LearnedEvent,
    learned_alarm_events,
    view_for,
)
from src.mesh import spec_v1

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


@dataclass(frozen=True)
class _Prop:
    name: str


@dataclass(frozen=True)
class _Set:
    name: str
    props: Mapping[int, str]

    def get_prop_by_key(self, key: int) -> _Prop | None:
        return _Prop(self.props[key]) if key in self.props else None


@dataclass(frozen=True)
class _Learned:
    feature_set: _Set
    bundle_sha: str
    schema_sha: str
    hints: Mapping[str, Any] = field(default_factory=dict)


PROPS = {0: "level", 5: "faults", 6: "cleared", 7: "seen", 8: "mode"}


def climate(bundle: str = "b1", schema: str = "s1", bits: Mapping[str, Any] | None = None, **roles: int) -> _Learned:
    block: dict[str, Any] = {"active": 5, "rtn": 6, "ack": 7, "state": 8, **roles}
    block["bits"] = (
        bits
        if bits is not None
        else {
            "0": {"label": "Fan stalled", "severity": "critical"},
            "3": {"label": "Filter due", "severity": "info"},
        }
    )
    return _Learned(_Set("climate", PROPS), bundle, schema, {"label": "Climate", "alarms": block})


@pytest.fixture
def registry() -> Iterator[LearnedAlarmRegistry]:
    r = LearnedAlarmRegistry()
    yield r
    r.reset()


def test_every_spec_severity_maps_to_one_engine_tier() -> None:
    assert set(SEVERITY_TIERS) == set(spec_v1.SEVERITIES)
    assert set(SEVERITY_TIERS.values()) <= {"info", "warning", "critical"}
    assert len(set(SEVERITY_TIERS.values())) == len(spec_v1.SEVERITIES)


def test_the_roles_become_property_names_and_the_bits_keep_label_and_tier() -> None:
    view = view_for(climate())
    assert view is not None
    assert (view.active, view.rtn, view.ack, view.state) == ("faults", "cleared", "seen", "mode")
    assert view.message(0) == "Fan stalled"
    assert view.tier(0) == "critical"
    assert view.tier(3) == "info"
    # A bit the block does not describe still raises, under the set's label.
    assert view.message(9) == "Climate alarm 9"
    assert view.tier(9) == "warning"


def test_a_set_with_no_active_property_has_no_alarms() -> None:
    assert view_for(_Learned(_Set("climate", PROPS), "b2", "s2", {"label": "Climate"})) is None
    assert view_for(climate(bundle="b3", active=99)) is None


def test_the_view_is_kept_per_bundle_and_schema() -> None:
    a = view_for(climate(bundle="ba", bits={"1": {"label": "Door open", "severity": "warning"}}))
    b = view_for(climate(bundle="bb", bits={"1": {"label": "Leak", "severity": "critical"}}))
    assert a is not None
    assert b is not None
    assert (a.message(1), b.message(1)) == ("Door open", "Leak")


def test_active_bits_raise_and_rtn_bits_return_to_normal(registry: LearnedAlarmRegistry) -> None:
    data = {"climate": {"faults": 0b0001, "cleared": 0b1001}}
    events = learned_alarm_events("node-1", data, [climate(bundle="e1")], compiled=(), registry=registry)
    # Bit 0 is both active and RTN: active wins, so it is not returned to normal.
    assert events == [
        LearnedEvent("climate", 0, True, "Fan stalled"),
        LearnedEvent("climate", 3, False, "Filter due"),
    ]


def test_a_compiled_set_keeps_its_name(registry: LearnedAlarmRegistry) -> None:
    data = {"climate": {"faults": 1}}
    assert learned_alarm_events("node-1", data, [climate(bundle="c1")], compiled={"climate"}, registry=registry) == []
    assert not registry.is_learned("climate")


def test_two_apps_reuse_one_set_name_with_their_own_bits(registry: LearnedAlarmRegistry) -> None:
    first = climate(bundle="app-a", bits={"2": {"label": "Too hot", "severity": "critical"}})
    second = climate(bundle="app-b", bits={"2": {"label": "Lid open", "severity": "info"}}, ack=0)
    data = {"climate": {"faults": 0b100}}
    a = learned_alarm_events("node-a", data, [first], compiled=(), registry=registry)
    b = learned_alarm_events("node-b", data, [second], compiled=(), registry=registry)

    assert [e.message for e in a] == ["Too hot"]
    assert [e.message for e in b] == ["Lid open"]
    assert registry.bit_severity("node-a", "climate", 2) == "critical"
    assert registry.bit_severity("node-b", "climate", 2) == "info"
    assert registry.ack_prop("node-a", "climate", default="alarms_ack") == "seen"
    assert registry.ack_prop("node-b", "climate", default="alarms_ack") == "level"


def test_the_registry_answers_for_learned_sets_only(registry: LearnedAlarmRegistry) -> None:
    learned_alarm_events("node-1", {}, [climate(bundle="r1")], compiled=(), registry=registry)
    assert registry.is_learned("climate")
    assert not registry.is_learned("envsns")
    assert registry.ack_prop("node-1", "envsns", default="alarms_ack") == "alarms_ack"
    assert registry.bit_severity("node-1", "envsns", 0) is None
    assert registry.bit_severity("node-2", "climate", 0) is None


def test_a_set_with_no_ack_role_takes_no_acknowledgement(registry: LearnedAlarmRegistry) -> None:
    learned = _Learned(_Set("climate", PROPS), "n1", "s1", {"alarms": {"active": 5}})
    learned_alarm_events("node-1", {}, [learned], compiled=(), registry=registry)
    assert registry.ack_prop("node-1", "climate", default="alarms_ack") is None


def test_a_node_that_leaves_its_bundle_is_forgotten(registry: LearnedAlarmRegistry) -> None:
    learned_alarm_events("node-1", {}, [climate(bundle="f1")], compiled=(), registry=registry)
    learned_alarm_events("node-1", {}, [], compiled=(), registry=registry)
    assert not registry.is_learned("climate")


def test_the_type_name_is_stable() -> None:
    # A shipped alarm type is public interface: cloud queries read it.
    assert APP_ALARM_TYPE == "app_alarm"
