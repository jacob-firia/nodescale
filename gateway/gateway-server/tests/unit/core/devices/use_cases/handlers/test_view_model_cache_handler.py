# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for view_model_cache_handler."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.view_model_cache_handler import (
    make_view_model_cache_handler,
)

pytestmark = pytest.mark.unit


def _make_result(mac: str = "AA:BB:CC:DD:EE:01") -> PollResult:
    return PollResult(
        device_id=mac,
        success=True,
        raw_data={"envsns": {"air_temp": 20.0}},
        reason=None,
        connectivity=ConnectivityInfo(
            status="online",
            poll_count=10,
            response_count=10,
            failed_polls=0,
            last_seen=1000.0,
            uri=None,
        ),
    )


class TestViewModelCacheHandler:
    def test_handler_calls_recompute_for_node(self) -> None:
        cache = MagicMock()
        cache.recompute_for_node.return_value = []
        node_registry = MagicMock()
        node = MagicMock()
        node_registry.get.return_value = node
        ctx_service = MagicMock()
        ctx_service.build_for_node.return_value = {}
        settings_service = MagicMock()
        settings_service.get_view_model_cache_enabled.return_value = True

        handler = make_view_model_cache_handler(
            cache=cache,
            node_registry=node_registry,
            context_service=ctx_service,
            settings_service=settings_service,
        )
        handler(MagicMock(), _make_result())

        cache.recompute_for_node.assert_called_once()
        node_arg = cache.recompute_for_node.call_args[0][0]
        assert node_arg is node

    def test_handler_no_ops_when_cache_disabled(self) -> None:
        cache = MagicMock()
        node_registry = MagicMock()
        ctx_service = MagicMock()
        settings_service = MagicMock()
        settings_service.get_view_model_cache_enabled.return_value = False

        handler = make_view_model_cache_handler(
            cache=cache,
            node_registry=node_registry,
            context_service=ctx_service,
            settings_service=settings_service,
        )
        handler(MagicMock(), _make_result())

        cache.recompute_for_node.assert_not_called()

    def test_handler_no_ops_when_node_missing(self) -> None:
        cache = MagicMock()
        node_registry = MagicMock()
        node_registry.get.return_value = None
        ctx_service = MagicMock()
        settings_service = MagicMock()
        settings_service.get_view_model_cache_enabled.return_value = True

        handler = make_view_model_cache_handler(
            cache=cache,
            node_registry=node_registry,
            context_service=ctx_service,
            settings_service=settings_service,
        )
        handler(MagicMock(), _make_result())

        cache.recompute_for_node.assert_not_called()

    def test_handler_swallows_exceptions_and_logs(self, caplog: Any) -> None:
        cache = MagicMock()
        cache.recompute_for_node.side_effect = RuntimeError("builder blew up")
        node_registry = MagicMock()
        node_registry.get.return_value = MagicMock()
        ctx_service = MagicMock()
        settings_service = MagicMock()
        settings_service.get_view_model_cache_enabled.return_value = True

        handler = make_view_model_cache_handler(
            cache=cache,
            node_registry=node_registry,
            context_service=ctx_service,
            settings_service=settings_service,
        )
        # Must not raise
        handler(MagicMock(), _make_result())

        assert "view_model_cache_handler" in caplog.text
        assert "blew up" in caplog.text
