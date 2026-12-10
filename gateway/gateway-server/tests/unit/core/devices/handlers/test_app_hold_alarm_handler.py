# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for make_app_hold_alarm_handler: the safe hold as a condition alarm.

While a node reports app.sta HOLD the alarm stays active, saying why and, in a
crash loop, how many hourly retries the hold has given the application; a
further retry raises it again with the new count; leaving the hold returns it
to normal. What a product's hold does comes from its pack, by application name,
never from the core.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.use_cases.alarm_domain import APP_HOLD_ALARM_ID
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.app_hold_alarm_handler import (
    format_app_hold_message,
    make_app_hold_alarm_handler,
)
from src.core.firmware.constants import AppError, AppState

pytestmark = pytest.mark.unit

MAC = "00:00:5E:EF:10:00:00:0C"
NODE = "node-00:00:5E:EF:10:00:00:0C"
EFFECT = "The device is held safe."


class _Nodes:
    def __init__(self) -> None:
        self.app: dict[str, Any] | None = None

    def get(self, device_id: str) -> Any:
        node = MagicMock()
        node.get_feature_data.side_effect = lambda name: dict(self.app) if name == "app" and self.app else None
        return node

    def node_for_mac(self, mac: str) -> str | None:
        return NODE


def _report(handler: Any, nodes: _Nodes, **app: Any) -> None:
    nodes.app = app
    handler(
        MagicMock(),
        PollResult(
            device_id=MAC,
            success=True,
            raw_data={"app": dict(app)},
            reason=None,
            connectivity=ConnectivityInfo(
                status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1000.0, uri=None
            ),
        ),
    )


def _alarm(registry: AlarmRegistry) -> Any:
    mgr = registry.get(NODE)
    return None if mgr is None else mgr.active_alarms.get((NODE, "app", APP_HOLD_ALARM_ID))


@pytest.fixture
def setup() -> tuple[AlarmRegistry, _Nodes, Any]:
    registry = AlarmRegistry()
    nodes = _Nodes()
    handler = make_app_hold_alarm_handler(registry, nodes, {"widget": EFFECT})  # type: ignore[arg-type]
    return registry, nodes, handler


def _loop(handler: Any, nodes: _Nodes, hold_try: int) -> None:
    _report(handler, nodes, cur="widget@1.2.0", sta=int(AppState.HOLD), err=int(AppError.CRASH_LOOP), holdTry=hold_try)


class TestAppHoldAlarm:
    def test_a_running_application_raises_nothing(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, cur="widget@1.2.0", sta=int(AppState.ACTIVE), err=0)
        assert _alarm(registry) is None

    def test_a_crash_loop_holds_the_alarm_with_its_retries(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _report(handler, nodes, cur="widget@1.2.0", sta=int(AppState.ACTIVE), err=0)
        _loop(handler, nodes, 0)
        alarm = _alarm(registry)
        assert alarm is not None
        assert alarm.alarm_type == "app_failure"
        assert not alarm.returned_to_normal, "a condition: active while the hold runs"
        assert alarm.message == (
            "Safe hold running in place of widget@1.2.0: it failed 5 times in a row; no hourly retry yet. " + EFFECT
        )

        _loop(handler, nodes, 2)  # two hourly retries, both failed
        alarm = _alarm(registry)
        assert alarm is not None
        assert "2 hourly retries so far" in alarm.message
        assert not alarm.returned_to_normal, "the hold resumed after the retry"

        _report(handler, nodes, cur="widget@1.2.0", sta=int(AppState.ACTIVE), err=0)
        alarm = _alarm(registry)
        assert alarm is None or alarm.returned_to_normal

    def test_an_unchanged_hold_raises_nothing_new(self, setup: tuple[AlarmRegistry, _Nodes, Any]) -> None:
        registry, nodes, handler = setup
        _loop(handler, nodes, 1)
        first = _alarm(registry)
        _loop(handler, nodes, 1)
        assert _alarm(registry) is first
        assert first is not None
        assert first.occurrence_count == 1

    def test_a_hold_with_no_application_says_why(self) -> None:
        assert format_app_hold_message("", int(AppError.NONE), 0, "") == (
            "Safe hold running: no application is installed"
        )
        assert format_app_hold_message("", int(AppError.DAMAGED), 0, "").startswith(
            "Safe hold running: the installed application is damaged"
        )

    def test_another_products_application_gets_no_effect(self) -> None:
        message = format_app_hold_message("other@1.0.0", int(AppError.CRASH_LOOP), 1, "")
        assert message.endswith("1 hourly retry so far")
