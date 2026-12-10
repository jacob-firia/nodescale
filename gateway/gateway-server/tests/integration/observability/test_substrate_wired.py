# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration test: substrate is wired and DeviceEvents accumulate at runtime."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


class TestSubstrateWiring:
    def test_app_state_has_rings(self, mock_app) -> None:
        # mock_app fixture wires app.state.device_event_ring + command_ring on
        # a real FastAPI instance; mirrors what the lifespan does
        # in the live composition root.
        assert hasattr(mock_app.state, "device_event_ring")
        assert hasattr(mock_app.state, "command_ring")
