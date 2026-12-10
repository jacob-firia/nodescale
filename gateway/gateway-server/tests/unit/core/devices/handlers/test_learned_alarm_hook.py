# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm handler raises a learned set's alarm bits through the real alarm engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.learned_alarms import APP_ALARM_TYPE, LEARNED_ALARMS
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.handlers.alarm_handler import make_alarm_handler

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

pytestmark = pytest.mark.unit

DEVICE = "AA:BB:CC:DD:EE:01"
NODE = "node-001"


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
    bundle_sha: str = "hook-bundle"
    schema_sha: str = "hook-schema"
    hints: Mapping[str, Any] = field(
        default_factory=lambda: {
            "label": "Climate",
            "alarms": {
                "active": 5,
                "rtn": 6,
                "ack": 7,
                "bits": {"0": {"label": "Fan stalled", "severity": "critical"}},
            },
        }
    )


CLIMATE = _Learned(_Set("climate", {5: "faults", 6: "cleared", 7: "seen"}))


@pytest.fixture(autouse=True)
def _clean_registry() -> Iterator[None]:
    yield
    LEARNED_ALARMS.reset()


def _poll() -> PollResult:
    return PollResult(
        device_id=DEVICE,
        success=True,
        raw_data={},
        reason=None,
        connectivity=ConnectivityInfo(
            status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1000.0, uri=None
        ),
    )


def _store() -> MagicMock:
    store = MagicMock()
    store.query.return_value = [NodeConfig(node_id=NODE, device_id=DEVICE, name="Row 1")]
    return store


def test_a_learned_bit_raises_returns_to_normal_and_stays_listed() -> None:
    alarms = AlarmRegistry(history_duration_hours=1)
    nodes = NodeRegistry()
    node = nodes.get_or_create(DEVICE)
    node.merge_feature_data("app", {"name": "climate", "hash": "0123456789abcdef"})
    seen_states: list[Mapping[str, Any]] = []

    def node_sets(app_state: Mapping[str, Any]) -> list[_Learned]:
        seen_states.append(app_state)
        return [CLIMATE]

    handler = make_alarm_handler(alarms, nodes, learned_sets=node_sets)

    node.merge_feature_data("climate", {"faults": 0b1, "cleared": 0})
    handler(_store(), _poll())
    mgr = alarms.get_or_create(NODE)
    alarm = mgr.active_alarms[(NODE, "climate", 0)]
    assert alarm.alarm_type == APP_ALARM_TYPE
    assert alarm.message == "Fan stalled"
    assert alarm.device_id == DEVICE
    assert not alarm.returned_to_normal
    assert seen_states[0]["hash"] == "0123456789abcdef"

    node.merge_feature_data("climate", {"faults": 0, "cleared": 0b1})
    handler(_store(), _poll())
    alarm = mgr.active_alarms[(NODE, "climate", 0)]
    assert alarm.returned_to_normal
    assert not alarm.acknowledged


def test_without_learned_sets_the_handler_raises_nothing_for_them() -> None:
    alarms = AlarmRegistry(history_duration_hours=1)
    nodes = NodeRegistry()
    node = nodes.get_or_create(DEVICE)
    node.merge_feature_data("app", {"name": "climate"})
    node.merge_feature_data("climate", {"faults": 0b1})
    make_alarm_handler(alarms, nodes)(_store(), _poll())
    assert (NODE, "climate", 0) not in alarms.get_or_create(NODE).active_alarms
