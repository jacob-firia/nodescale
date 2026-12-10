# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for auto_commission_handler.

Verifies the factory produces a callable and the handler:
- is a no-op when the device is already commissioned (NodeConfig exists)
- calls auto_commission_node when the device is unknown
- passes the correct arguments to auto_commission_node
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.handlers.auto_commission_handler import make_auto_commission_handler
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem

pytestmark = pytest.mark.unit


def _make_poll_result(device_id: str, *, success: bool = True, is_full: bool = True) -> PollResult:
    return PollResult(
        device_id=device_id,
        success=success,
        raw_data=None,
        reason=None,
        is_full=is_full,
        connectivity=ConnectivityInfo(
            status="online",
            poll_count=1,
            response_count=1,
            failed_polls=0,
            last_seen=1000.0,
            uri=None,
        ),
    )


def _make_store_with_config(device_id: str) -> MagicMock:
    config = NodeConfig(node_id="node-001", device_id=device_id, name="Row 1")
    store = MagicMock()
    store.query.return_value = [config]
    return store


def _make_empty_store() -> MagicMock:
    store = MagicMock()
    store.query.return_value = []
    return store


class TestMakeAutoCommissionHandler:
    def test_returns_callable(self) -> None:
        handler = make_auto_commission_handler(
            db=MagicMock(),
            alarm_registry=MagicMock(),
        )
        assert callable(handler)

    def test_noop_when_already_commissioned(self) -> None:
        """Handler exits early when the device already has a NodeConfig."""
        device_id = "AA:BB:CC:DD:EE:01"
        store = _make_store_with_config(device_id)

        with patch(
            "src.core.devices.use_cases.handlers.auto_commission_handler.auto_commission_node"
        ) as mock_commission:
            handler = make_auto_commission_handler(
                db=MagicMock(),
                alarm_registry=MagicMock(),
            )
            handler(store, _make_poll_result(device_id))

        mock_commission.assert_not_called()

    def test_calls_auto_commission_for_unknown_device(self) -> None:
        """auto_commission_node is called when the device has no NodeConfig."""
        device_id = "AA:BB:CC:DD:EE:02"
        store = _make_empty_store()
        db = MagicMock()
        alarm_registry = MagicMock()

        with patch(
            "src.core.devices.use_cases.handlers.auto_commission_handler.auto_commission_node"
        ) as mock_commission:
            handler = make_auto_commission_handler(
                db=db,
                alarm_registry=alarm_registry,
            )
            handler(store, _make_poll_result(device_id))

        mock_commission.assert_called_once_with(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
            mesh_service=None,
            position_source=(SourceKind.SYNC, SourceSubsystem.NV_AUTO_CAPTURE),
        )

    def test_noop_when_differential_get(self) -> None:
        """success=True but is_full=False (normal differential get) — no commission."""
        device_id = "AA:BB:CC:DD:EE:03"
        store = _make_empty_store()

        with patch(
            "src.core.devices.use_cases.handlers.auto_commission_handler.auto_commission_node"
        ) as mock_commission:
            handler = make_auto_commission_handler(
                db=MagicMock(),
                alarm_registry=MagicMock(),
            )
            handler(store, _make_poll_result(device_id, success=True, is_full=False))

        mock_commission.assert_not_called()

    def test_noop_when_failed_full_read(self) -> None:
        """success=False with is_full=True (fget that timed out) — no commission."""
        device_id = "AA:BB:CC:DD:EE:04"
        store = _make_empty_store()

        with patch(
            "src.core.devices.use_cases.handlers.auto_commission_handler.auto_commission_node"
        ) as mock_commission:
            handler = make_auto_commission_handler(
                db=MagicMock(),
                alarm_registry=MagicMock(),
            )
            handler(store, _make_poll_result(device_id, success=False, is_full=True))

        mock_commission.assert_not_called()

    def test_commissions_on_successful_full_read(self) -> None:
        """success=True and is_full=True — this is the only path that commissions."""
        device_id = "AA:BB:CC:DD:EE:05"
        store = _make_empty_store()
        db = MagicMock()
        alarm_registry = MagicMock()

        with patch(
            "src.core.devices.use_cases.handlers.auto_commission_handler.auto_commission_node"
        ) as mock_commission:
            handler = make_auto_commission_handler(
                db=db,
                alarm_registry=alarm_registry,
            )
            handler(store, _make_poll_result(device_id, success=True, is_full=True))

        mock_commission.assert_called_once_with(
            store=store,
            db=db,
            alarm_registry=alarm_registry,
            device_id=device_id,
            mesh_service=None,
            position_source=(SourceKind.SYNC, SourceSubsystem.NV_AUTO_CAPTURE),
        )
