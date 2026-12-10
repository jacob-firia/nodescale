# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for MockNetManager state transitions."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.simulation.manager import MockNetManager

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# TestMockNetManagerState
# ---------------------------------------------------------------------------


class TestMockNetManagerState:
    """Test MockNetManager state management (no real network)."""

    def test_initial_state_not_running(self) -> None:
        manager = MockNetManager()
        assert manager.is_running is False

    def test_get_status_when_not_running(self) -> None:
        manager = MockNetManager()
        status = manager.get_status()
        assert status["running"] is False
        assert status["node_count"] == 0
        assert status["scenario"] is None

    def test_default_scenario_configurable(self) -> None:
        manager = MockNetManager(default_scenario="large_fleet", control_port=9999)
        assert manager._default_scenario == "large_fleet"
        assert manager._control_port == 9999


# ---------------------------------------------------------------------------
# TestMockNetManagerStartupFailure
# ---------------------------------------------------------------------------


class TestMockNetManagerStartupFailure:
    """Test MockNetManager behaviour when MockNetwork.start() raises."""

    def _make_failing_mock_network(self, exc: Exception) -> MagicMock:
        """Return a MockNetwork mock whose start() raises *exc*."""
        mock_network = MagicMock()
        mock_network.is_running = False
        mock_network.start = AsyncMock(side_effect=exc)
        mock_network.stop = AsyncMock()
        return mock_network

    async def test_start_failure_clears_network_reference(self) -> None:
        """After a failed start(), _network must be None and is_running False."""
        manager = MockNetManager()
        err = OSError("address already in use")
        mock_network = self._make_failing_mock_network(err)

        # Patch the source module so the lazy `from src.simulation.mock.network import MockNetwork`
        # inside MockNetManager.start() receives our mock.
        with patch("src.simulation.mock.network.MockNetwork", return_value=mock_network):
            await manager.start()

        assert manager._network is None
        assert manager.is_running is False

    async def test_start_failure_does_not_raise_attribute_error(self) -> None:
        """A failed start() must not crash with AttributeError.

        _run()'s cleanup clears ``_network`` before start() looks at it again.
        """
        manager = MockNetManager()
        err = OSError("address already in use")
        mock_network = self._make_failing_mock_network(err)

        with patch("src.simulation.mock.network.MockNetwork", return_value=mock_network):
            try:
                await manager.start()
            except AttributeError as exc:
                pytest.fail(f"start() raised AttributeError: {exc}")

    async def test_stop_after_failed_start_returns_cleanly(self) -> None:
        """stop() called after a failed start() must return cleanly with running=False."""
        manager = MockNetManager()
        err = OSError("address already in use")
        mock_network = self._make_failing_mock_network(err)

        with patch("src.simulation.mock.network.MockNetwork", return_value=mock_network):
            await manager.start()

        # stop() on an already-stopped manager must not raise
        status = await manager.stop()
        assert status["running"] is False


# ---------------------------------------------------------------------------
# TestMockNetManagerStartupWait
# ---------------------------------------------------------------------------


class TestMockNetManagerStartupWait:
    """start() wakes when the network is up, not on a polling tick."""

    async def test_start_returns_as_soon_as_the_network_is_up(self) -> None:
        network = MagicMock()
        network.is_running = False

        async def _start(**_kwargs: Any) -> None:
            network.is_running = True

        network.start = AsyncMock(side_effect=_start)
        network.stop = AsyncMock()
        status = {"running": True, "scenario": "default", "node_count": 0, "online_count": 0, "offline_count": 0}
        network.get_status = MagicMock(return_value=status)
        manager = MockNetManager()
        loop = asyncio.get_running_loop()

        with patch("src.simulation.mock.network.MockNetwork", return_value=network):
            began = loop.time()
            started = await manager.start()
            waited = loop.time() - began

        assert started["running"] is True
        assert manager.is_running is True
        assert waited < 0.05
        await manager.stop()


# ---------------------------------------------------------------------------
# TestMockNetManagerAttach
# ---------------------------------------------------------------------------


class TestMockNetManagerAttach:
    """Test attaching a MockNetwork the caller owns.

    An end-to-end harness builds a network over its own nodes and attaches it,
    so the ``/api/v1/dev/mocknet/*`` endpoints reach them.
    """

    @staticmethod
    def _running_network(status: dict | None = None) -> MagicMock:
        """Return a MockNetwork mock that reports itself running."""
        network = MagicMock()
        network.is_running = True
        network.stop = AsyncMock()
        network.get_status = MagicMock(
            return_value=status
            or {
                "running": True,
                "scenario": "default",
                "node_count": 9,
                "online_count": 9,
                "offline_count": 0,
            }
        )
        return network

    def test_attach_network_makes_is_running_true(self) -> None:
        """is_running must reflect an externally-attached running network."""
        manager = MockNetManager()
        manager.attach_network(self._running_network())
        assert manager.is_running is True

    def test_get_status_delegates_to_attached_network(self) -> None:
        """get_status must read from the attached network, not the empty default."""
        manager = MockNetManager()
        manager.attach_network(self._running_network())
        status = manager.get_status()
        assert status["running"] is True
        assert status["scenario"] == "default"
        assert status["node_count"] == 9

    def test_attach_twice_raises(self) -> None:
        """Attaching when a network is already present must fail loudly."""
        manager = MockNetManager()
        manager.attach_network(self._running_network())
        with pytest.raises(RuntimeError, match="already has a network attached"):
            manager.attach_network(self._running_network())

    async def test_start_when_attached_raises(self) -> None:
        """start() must refuse to clobber an externally-attached network."""
        manager = MockNetManager()
        manager.attach_network(self._running_network())
        with pytest.raises(RuntimeError, match="already running"):
            await manager.start()

    def test_is_running_false_when_attached_network_stopped(self) -> None:
        """is_running must follow the attached network's own running flag."""
        manager = MockNetManager()
        network = self._running_network()
        manager.attach_network(network)
        assert manager.is_running is True

        # Network reports itself stopped (e.g. it crashed in its own thread).
        network.is_running = False
        assert manager.is_running is False
