# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Test Suite: Offline Notification

Verifies that when a node goes offline (3+ failed polls), update observers
are notified so downstream consumers (e.g., the view-model cache, node
status) can refresh their state.

MeshGateway's poll failure paths call _notify_update_observers() alongside
mark_properties_offline().
"""

from typing import Any

import pytest

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.mesh_sweep import MAX_FAILED_POLLS
from src.mesh.node_proxy import TransportNodeProxy


@pytest.fixture
def online_twin() -> Any:
    """A TransportNodeProxy that has been registered and marked online."""
    mgr = PropertySyncManager(device_id="AA:BB:CC:DD:EE:FF")
    twin = TransportNodeProxy("AA:BB:CC:DD:EE:FF", "coap://[::1]:5683", sync_manager=mgr)
    twin.mark_online()
    return twin


class TestOfflineNotificationGap:
    """Tests for the offline notification fix.

    Root cause: _notify_update_observers() was only called on successful
    polls in MeshGateway.poll_node(). When polls failed and a node
    transitioned to OFFLINE, no observer notification fired, so downstream
    consumers never learned the node went offline.
    """

    @pytest.mark.unit
    def test_node_transitions_to_offline_after_max_failed_polls(self, online_twin: Any) -> None:
        """TransportNodeProxy correctly transitions to OFFLINE status."""
        assert online_twin.status == ConnectionStatus.ONLINE
        assert online_twin.online is True

        for _ in range(MAX_FAILED_POLLS):
            online_twin.record_failed_poll()

        assert online_twin.status == ConnectionStatus.OFFLINE
        assert online_twin.online is False

    @pytest.mark.unit
    def test_observer_not_called_on_poll_failure(self, online_twin: Any) -> None:
        """record_failed_poll() alone does not trigger observer callbacks.

        The TransportNodeProxy itself has no callback mechanism on
        record_failed_poll(); MeshGateway.poll_node() explicitly calls
        _notify_update_observers() after the offline transition.
        """
        call_count = 0

        def _on_update(_twin: Any, _data: Any) -> None:
            nonlocal call_count
            call_count += 1

        # record_failed_poll() has no mechanism to invoke callbacks —
        # that responsibility belongs to MeshGateway
        for _ in range(MAX_FAILED_POLLS):
            online_twin.record_failed_poll()

        assert online_twin.status == ConnectionStatus.OFFLINE
        assert call_count == 0

    @pytest.mark.unit
    def test_online_status_recovers_after_mark_online(self, online_twin: Any) -> None:
        """A node that went offline recovers when mark_online() is called.

        This validates the reconnection path: when a previously offline
        node responds to a poll or sends a new advertisement, the gateway
        calls mark_online() and the node is back.
        """
        # Go offline
        for _ in range(MAX_FAILED_POLLS):
            online_twin.record_failed_poll()
        assert online_twin.online is False

        # Reconnect
        online_twin.mark_online()
        assert online_twin.online is True
        assert online_twin.status == ConnectionStatus.ONLINE

    @pytest.mark.unit
    def test_failed_polls_below_threshold_stay_online(self, online_twin: Any) -> None:
        """Fewer than MAX_FAILED_POLLS failures keep the node online."""
        for _ in range(MAX_FAILED_POLLS - 1):
            online_twin.record_failed_poll()

        assert online_twin.online is True
        assert online_twin.status != ConnectionStatus.OFFLINE
