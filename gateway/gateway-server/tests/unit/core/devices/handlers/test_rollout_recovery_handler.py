# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the rollout-recovery NodeStatusChangeObserver factory."""

from unittest.mock import Mock

from src.core.devices.use_cases.handlers.rollout_recovery_handler import (
    make_rollout_recovery_observer,
)
from src.mesh.feature_data import ConnectionStatus


def test_observer_calls_on_node_recovered_on_offline_to_online() -> None:
    coordinator = Mock()
    observer = make_rollout_recovery_observer(coordinator)

    observer("AA:BB:CC:DD:EE:01", ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

    coordinator.on_node_recovered.assert_called_once_with("AA:BB:CC:DD:EE:01")


def test_observer_ignores_online_to_offline_transition() -> None:
    coordinator = Mock()
    observer = make_rollout_recovery_observer(coordinator)

    observer("AA:BB:CC:DD:EE:01", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

    coordinator.on_node_recovered.assert_not_called()


def test_observer_ignores_online_to_online_transition() -> None:
    """Spurious ONLINE→ONLINE transitions (e.g. an observer pipeline that
    republishes stable state) must NOT trigger on_node_recovered — we only
    want to react to genuine edges from OFFLINE to ONLINE. The factory's
    ``old != ConnectionStatus.ONLINE`` guard enforces this."""
    coordinator = Mock()
    observer = make_rollout_recovery_observer(coordinator)

    observer("AA:BB:CC:DD:EE:01", ConnectionStatus.ONLINE, ConnectionStatus.ONLINE)

    coordinator.on_node_recovered.assert_not_called()
