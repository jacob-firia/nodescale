# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the identify_device use case.

identify_device returns the outcome of set_single_property, not True
unconditionally. For RW (non-NV) properties like node.do_id,
set_single_property returns status='failed' when the node is offline (offline
gating) rather than raising, and the UI must not show the LED as activated
when the write was rejected.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.device_actions import identify_device, reboot_device
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

_NODE_ID = "node-1"
_DEVICE_ID = "AA:BB:CC:DD:EE:FF"

_PATCH_TARGET = "src.core.devices.use_cases.commands.device_actions.set_single_property"


def _build_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _NODE_ID,
        NodeConfig(node_id=_NODE_ID, device_id=_DEVICE_ID, name=_NODE_ID),
        source="test_setup",
    )
    return store


class TestIdentifyDeviceOfflineRejection:
    """identify_device must return False when set_single_property rejects the write."""

    def test_returns_false_when_write_fails(self) -> None:
        """Offline node returns status='failed'; identify_device must propagate False."""
        failed_response = MagicMock()
        failed_response.status = "failed"

        with patch(_PATCH_TARGET, return_value=failed_response):
            result = identify_device(
                store=_build_store(),
                mesh_service=MagicMock(),
                node_id=_NODE_ID,
                active=True,
            )

        assert result is False

    def test_returns_true_when_write_queued(self) -> None:
        """Online node returns status='queued'; identify_device must return True."""
        queued_response = MagicMock()
        queued_response.status = "queued"

        with patch(_PATCH_TARGET, return_value=queued_response):
            result = identify_device(
                store=_build_store(),
                mesh_service=MagicMock(),
                node_id=_NODE_ID,
                active=True,
            )

        assert result is True

    def test_returns_false_when_node_missing(self) -> None:
        """Missing node config short-circuits before calling set_single_property."""
        store = Store()
        store.register(NodeConfig)

        result = identify_device(
            store=store,
            mesh_service=MagicMock(),
            node_id="no-such-wp",
            active=True,
        )

        assert result is False


class TestRebootDevice:
    """reboot_device writes node.rebootTmo; mirrors identify_device offline gating."""

    def test_returns_true_when_write_queued(self) -> None:
        queued_response = MagicMock()
        queued_response.status = "queued"

        with patch(_PATCH_TARGET, return_value=queued_response) as mocked:
            result = reboot_device(
                store=_build_store(),
                mesh_service=MagicMock(),
                node_id=_NODE_ID,
                delay_seconds=5,
            )

        assert result is True
        call_kwargs = mocked.call_args.kwargs
        assert call_kwargs["feature_set"] == NODE_SET
        assert call_kwargs["prop_name"] == "rebootTmo"
        assert call_kwargs["value"] == 5

    def test_returns_false_when_write_fails(self) -> None:
        """rebootTmo is RW non-NV; offline nodes return status='failed'."""
        failed_response = MagicMock()
        failed_response.status = "failed"

        with patch(_PATCH_TARGET, return_value=failed_response):
            result = reboot_device(
                store=_build_store(),
                mesh_service=MagicMock(),
                node_id=_NODE_ID,
                delay_seconds=5,
            )

        assert result is False

    def test_returns_false_when_node_missing(self) -> None:
        store = Store()
        store.register(NodeConfig)

        result = reboot_device(
            store=store,
            mesh_service=MagicMock(),
            node_id="no-such-wp",
            delay_seconds=5,
        )

        assert result is False
