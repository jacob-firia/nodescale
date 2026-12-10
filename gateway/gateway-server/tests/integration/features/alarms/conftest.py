# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Test fixtures for alarm subdomain."""

from typing import Any

import pytest

from src.core.alarms.use_cases.alarm_manager import AlarmConfigCache, AlarmManager


@pytest.fixture
def config_cache() -> Any:
    """Create empty alarm config cache for testing."""
    return AlarmConfigCache()


@pytest.fixture
def alarm_manager(config_cache: Any) -> Any:
    """Create AlarmManager for testing.

    Note: Uses AlarmConfigCache, which holds every device's thresholds.
    """
    return AlarmManager(
        history_duration_hours=72,
        config_cache=config_cache,
    )


@pytest.fixture
def sample_threshold_config() -> Any:
    """Sample threshold configuration for testing."""
    return {
        "alarm_id": 0,
        "channel": 1,
        "threshold_trip": 80.0,
        "threshold_rtn": 75.0,
        "description": "Probe 1 high temp",
    }
