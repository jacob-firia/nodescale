# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for make_app_failure_alarm_handler (TheoryOfOps.md 5.8).

The handler alarms when a node's app.crashCnt rises: an event alarm, ACTIVE
then RTN in one call, so it can be acknowledged at once. The first sight of a
device only records its count, and a count that falls is the new baseline.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.alarm_domain import APP_FAILURE_ALARM_ID, classify_alarm_type
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.app_failure_alarm_handler import (
    format_app_failure_message,
    make_app_failure_alarm_handler,
)
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

MAC = "00:00:5E:EF:10:00:00:0B"
NODE = "node-00:00:5E:EF:10:00:00:0B"


class _Nodes:
    """The two NodeRegistry calls the handler makes, over a mutable app set."""

    def __init__(self) -> None:
        self.app: dict[str, Any] | None = None
        self.linked = True

    def get(self, device_id: str) -> Any:
        node = MagicMock()
        node.get_feature_data.side_effect = lambda name: dict(self.app) if name == "app" and self.app else None
        return node

    def node_for_mac(self, mac: str) -> str | None:
        return NODE if self.linked else None


def _poll(raw: dict[str, dict[str, Any]] | None) -> PollResult:
    return PollResult(
        device_id=MAC,
        success=True,
        raw_data=raw,
        reason=None,
        connectivity=ConnectivityInfo(
            status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1000.0, uri=None
        ),
    )


def _report(handler: Any, nodes: _Nodes, count: int, exc: str = "") -> None:
    nodes.app = {"cur": "envsensor@0.4.0", "crashCnt": count, "exc": exc}
    handler(MagicMock(), _poll({"app": {"crashCnt": count, "exc": exc}}))


def _app_alarm(registry: AlarmRegistry) -> Any:
    mgr = registry.get(NODE)
    if mgr is None:
        return None
    return mgr.active_alarms.get((NODE, "app", APP_FAILURE_ALARM_ID))


@pytest.fixture
def setup() -> tuple[AlarmRegistry, _Nodes, Any]:
    registry = AlarmRegistry()
    nodes = _Nodes()
    handler = make_app_failure_alarm_handler(registry, nodes)  # type: ignore[arg-type]
    return registry, nodes, handler


class TestAppFailureAlarm:
    def test_first_sight_seeds_without_alarming(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 7, "main.py:3 ValueError: x")
        assert _app_alarm(registry) is None

    def test_a_rise_raises_an_acknowledgeable_alarm(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 2)
        _report(handler, nodes, 3, "/apps/dev/tags.py:1 ValueError: p8 test crash")

        alarm = _app_alarm(registry)
        assert alarm is not None
        assert alarm.alarm_type == "app_failure"
        assert alarm.returned_to_normal, "an event alarm is RTN at once, so it can be acknowledged"
        assert alarm.message == "Application failed (3 on this node): /apps/dev/tags.py:1 ValueError: p8 test crash"

        mgr = registry.get(NODE)
        assert mgr is not None
        assert mgr.acknowledge_alarm_by_id(NODE, alarm.id)
        assert _app_alarm(registry) is None

    def test_another_rise_before_the_ack_counts_an_occurrence(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 0)
        _report(handler, nodes, 1)
        _report(handler, nodes, 4, "main.py returned")

        alarm = _app_alarm(registry)
        assert alarm is not None
        assert alarm.occurrence_count == 2
        assert alarm.message == "Application failed 3 times (4 on this node): main.py returned"

    def test_a_rise_after_an_ack_alarms_again(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 0)
        _report(handler, nodes, 1)
        first = _app_alarm(registry)
        mgr = registry.get(NODE)
        assert mgr is not None
        assert first is not None
        assert mgr.acknowledge_alarm_by_id(NODE, first.id)

        _report(handler, nodes, 2)
        again = _app_alarm(registry)
        assert again is not None
        assert again.id != first.id

    def test_an_unchanged_count_or_a_poll_without_app_does_nothing(
        self, setup: tuple[AlarmRegistry, _Nodes, Any]
    ) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 5)
        _report(handler, nodes, 5)
        handler(MagicMock(), _poll({NODE_SET: {"uptime": 1}}))
        handler(MagicMock(), _poll(None))
        assert _app_alarm(registry) is None

    def test_a_falling_count_is_the_new_baseline(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, 9)
        _report(handler, nodes, 0)  # NV erased, or a board replaced
        assert _app_alarm(registry) is None
        _report(handler, nodes, 1)
        alarm = _app_alarm(registry)
        assert alarm is not None
        assert alarm.message == "Application failed (1 on this node)"

    def test_an_uncommissioned_device_is_ignored(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        nodes.linked = False
        _report(handler, nodes, 0)
        _report(handler, nodes, 1)
        assert registry.get(NODE) is None


class TestAppFailureVocabulary:
    def test_the_app_set_classifies_as_app_failure(self) -> None:
        assert classify_alarm_type("app", "binary", APP_FAILURE_ALARM_ID) == "app_failure"

    def test_message_wording(self) -> None:
        assert format_app_failure_message(1, 1, "") == "Application failed (1 on this node)"
        assert format_app_failure_message(2, 5, "x") == "Application failed 2 times (5 on this node): x"

    def test_an_ack_of_an_app_alarm_writes_nothing_to_the_node(self) -> None:
        from src.core.alarms.use_cases.commands._helpers import _send_firmware_ack

        store = MagicMock()
        mesh = MagicMock()
        _send_firmware_ack(mesh, store, NODE, "app", APP_FAILURE_ALARM_ID)
        store.assert_not_called()
        assert not store.method_calls
        assert not mesh.method_calls
