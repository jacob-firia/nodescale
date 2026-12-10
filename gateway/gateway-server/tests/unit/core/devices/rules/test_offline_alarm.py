# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for offline alarm rules."""

import pytest

from src.core.alarms.use_cases.alarm_manager import (
    should_clear_offline_alarm,
    should_trigger_offline_alarm,
)

pytestmark = pytest.mark.unit


class TestShouldTriggerOfflineAlarm:
    """Tests for should_trigger_offline_alarm."""

    def test_triggers_when_goes_offline(self) -> None:
        assert should_trigger_offline_alarm(was_online=True, is_online=False, alarm_active=False)

    def test_no_trigger_when_already_active(self) -> None:
        assert not should_trigger_offline_alarm(was_online=True, is_online=False, alarm_active=True)

    def test_no_trigger_when_still_online(self) -> None:
        assert not should_trigger_offline_alarm(was_online=True, is_online=True, alarm_active=False)

    def test_no_trigger_when_was_already_offline(self) -> None:
        assert not should_trigger_offline_alarm(was_online=False, is_online=False, alarm_active=False)


class TestShouldClearOfflineAlarm:
    """Tests for should_clear_offline_alarm."""

    def test_clears_when_comes_back_online(self) -> None:
        assert should_clear_offline_alarm(was_online=False, is_online=True, alarm_active=True)

    def test_no_clear_when_inactive(self) -> None:
        assert not should_clear_offline_alarm(was_online=False, is_online=True, alarm_active=False)

    def test_no_clear_when_still_offline(self) -> None:
        assert not should_clear_offline_alarm(was_online=False, is_online=False, alarm_active=True)

    def test_no_clear_when_was_already_online(self) -> None:
        assert not should_clear_offline_alarm(was_online=True, is_online=True, alarm_active=True)
