# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Simple Mock Node for E2E Testing

Provides minimal mock node implementation following YAGNI principle.
Build incrementally as E2E test scenarios require additional functionality.
"""

import time
from typing import Any

from src.mesh.features_desc import NODE_SET


class SimpleMockNode:
    """Minimal mock node for E2E testing.

    Implements only the required interface: update_state() returning feature set data.
    Additional node types (alarming, intermittent, etc.) can be added as E2E tests need them.
    """

    def __init__(self, device_id: str, mac_address: str) -> None:
        """Initialize simple mock node.

        Args:
            device_id: Device identifier (e.g., "test-node-1")
            mac_address: MAC address (e.g., "AA:BB:CC:DD:EE:FF")
        """
        self.device_id = device_id
        self.mac_address = mac_address
        self._uptime_start = time.time()

        # Controllable state for testing
        self._temperature = 25.0

    def update_state(self) -> dict[str, Any]:
        """Return current node state as feature set data.

        Returns:
            Dict with the envsns and node feature sets
        """
        uptime_seconds = int(time.time() - self._uptime_start)

        return {
            "envsns": {
                "air_temp": self._temperature,
                "humidity": 45.0,
                "sensor_ok": True,
                "alarm": 0,
                "alarms_active": 0,
                "alarms_rtn": 0,
            },
            NODE_SET: {
                "uptime": uptime_seconds,
                "sysTmp": 30.0,
                "ledA1": False,
                "ledA2": False,
                "ledB1": False,
            },
        }

    def set_temperature(self, channel: int, temp: float) -> None:
        """Set temperature for testing alarm scenarios.

        Args:
            channel: Temperature channel (the sensor has one, channel 0)
            temp: Temperature value in Celsius
        """
        if channel == 0:
            self._temperature = temp
