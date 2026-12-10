# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for status_change_handler factory."""

from __future__ import annotations

import pytest

from src.core.devices.use_cases.handlers.status_change_handler import (
    make_sync_manager_status_observer,
)
from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus

pytestmark = pytest.mark.unit


class TestMakeSyncManagerStatusObserver:
    def test_returns_callable(self) -> None:
        cm = CommandsManager()
        observer = make_sync_manager_status_observer(cm)
        assert callable(observer)

    def test_observer_calls_sync_manager_on_offline_transition(self) -> None:
        """ONLINE -> OFFLINE forwards to handle_node_status_change(True)."""
        cm = CommandsManager()
        psm = cm.get_or_create("AA:BB:CC:DD:EE:FF")
        psm.set_desired_property("pwr", "iLim", 7.0)

        observer = make_sync_manager_status_observer(cm)
        observer("AA:BB:CC:DD:EE:FF", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        state = psm.get_property_sync_state("pwr", "iLim")
        assert state is not None
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        assert state.sync_status == SyncStatus.OFFLINE

    def test_observer_calls_sync_manager_on_online_transition(self) -> None:
        """OFFLINE -> ONLINE forwards to handle_node_status_change(False) and re-queues."""
        cm = CommandsManager()
        psm = cm.get_or_create("AA:BB:CC:DD:EE:FF")
        psm.set_desired_property("pwr", "iLim", 7.0)
        psm.handle_node_status_change(is_offline=True)

        observer = make_sync_manager_status_observer(cm)
        observer("AA:BB:CC:DD:EE:FF", ConnectionStatus.OFFLINE, ConnectionStatus.ONLINE)

        state = psm.get_property_sync_state("pwr", "iLim")
        assert state is not None
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        assert state.sync_status == SyncStatus.PENDING

    def test_observer_skips_devices_with_no_sync_manager(self) -> None:
        """Observer must NOT allocate a PropertySyncManager for unknown devices."""
        cm = CommandsManager()
        observer = make_sync_manager_status_observer(cm)

        # No sync manager has been created for this MAC.
        observer("UNKNOWN:MAC", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        # Registry must remain empty — no allocation.
        assert cm._sync_managers == {}

    def test_observer_treats_unknown_new_status_as_online(self) -> None:
        """Only ConnectionStatus.OFFLINE is treated as offline — UNKNOWN and ONLINE both map to is_offline=False."""
        cm = CommandsManager()
        psm = cm.get_or_create("AA:BB:CC:DD:EE:FF")
        psm.set_desired_property("pwr", "iLim", 7.0)
        psm.handle_node_status_change(is_offline=True)

        observer = make_sync_manager_status_observer(cm)
        observer("AA:BB:CC:DD:EE:FF", ConnectionStatus.OFFLINE, ConnectionStatus.UNKNOWN)

        # Property re-queued since UNKNOWN != OFFLINE -> is_offline=False.
        from src.core.devices.use_cases.commands.commands_domain import SyncStatus

        state = psm.get_property_sync_state("pwr", "iLim")
        assert state is not None
        assert state.sync_status == SyncStatus.PENDING

    def test_observer_does_not_propagate_sync_manager_exceptions(self) -> None:
        """The handler must NOT swallow exceptions from handle_node_status_change."""
        from unittest.mock import MagicMock

        fake_psm = MagicMock()
        fake_psm.handle_node_status_change.side_effect = RuntimeError("sync manager boom")
        fake_cm = MagicMock()
        fake_cm.get_existing_sync_manager.return_value = fake_psm

        observer = make_sync_manager_status_observer(fake_cm)

        # Exception must propagate — no try/except in the handler itself.
        with pytest.raises(RuntimeError, match="sync manager boom"):
            observer("AA:BB:CC:DD:EE:FF", ConnectionStatus.ONLINE, ConnectionStatus.OFFLINE)

        fake_cm.get_existing_sync_manager.assert_called_once_with("AA:BB:CC:DD:EE:FF")
        fake_psm.handle_node_status_change.assert_called_once_with(is_offline=True)
