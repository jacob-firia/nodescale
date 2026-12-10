# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ``write_recompute_handler``.

Verifies filter-on-watched-properties, the recompute, and the
exception-isolation contract (a recompute failure must NOT propagate up
the write chain — that would corrupt the canonical write path).
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.devices.use_cases.handlers.write_recompute_handler import (
    make_write_recompute_handler,
)

pytestmark = pytest.mark.unit


_WATCHED: frozenset[tuple[str, str]] = frozenset(
    {
        ("envsns", "sample_interval"),
        ("envsns", "heater_en"),
        ("envsns", "temp_high"),
    }
)


def _build_handler(
    *,
    cache_enabled: bool = True,
    node_present: bool = True,
    watched: frozenset[tuple[str, str]] = _WATCHED,
) -> tuple:
    cache = MagicMock()
    cache.recompute_for_node.return_value = []
    node_registry = MagicMock()
    node = MagicMock() if node_present else None
    node_registry.get.return_value = node
    ctx_service = MagicMock()
    ctx_service.build_for_node.return_value = {"sync_states": {}}
    settings_service = MagicMock()
    settings_service.get_view_model_cache_enabled.return_value = cache_enabled
    handler = make_write_recompute_handler(
        cache=cache,
        node_registry=node_registry,
        context_service=ctx_service,
        settings_service=settings_service,
        store=None,
        watched_properties=watched,
    )
    return handler, cache, node_registry, ctx_service


class TestWatchedFilter:
    def test_fires_for_watched_sample_interval(self) -> None:
        handler, cache, _registry, _ctx = _build_handler()
        handler("dev-1", "envsns", "sample_interval", 30, source="operator")
        cache.recompute_for_node.assert_called_once()

    def test_fires_for_watched_heater_enable(self) -> None:
        handler, cache, _registry, _ctx = _build_handler()
        handler("dev-1", "envsns", "heater_en", True, source="operator")
        cache.recompute_for_node.assert_called_once()

    def test_fires_for_watched_temp_high(self) -> None:
        handler, cache, _registry, _ctx = _build_handler()
        handler("dev-1", "envsns", "temp_high", 45.0, source="operator")
        cache.recompute_for_node.assert_called_once()

    def test_noops_for_unwatched_property(self) -> None:
        handler, cache, _registry, _ctx = _build_handler()
        handler("dev-1", "pwr", "vBat", 24.0, source="operator")
        cache.recompute_for_node.assert_not_called()

    def test_noops_for_unwatched_feature_set(self) -> None:
        handler, cache, _registry, _ctx = _build_handler()
        handler("dev-1", "tagctl", "sample_interval", 30, source="operator")
        cache.recompute_for_node.assert_not_called()


class TestGating:
    def test_noops_when_cache_disabled(self) -> None:
        handler, cache, _registry, _ctx = _build_handler(cache_enabled=False)
        handler("dev-1", "envsns", "sample_interval", 30)
        cache.recompute_for_node.assert_not_called()

    def test_noops_when_node_missing(self) -> None:
        handler, cache, _registry, _ctx = _build_handler(node_present=False)
        handler("dev-1", "envsns", "sample_interval", 30)
        cache.recompute_for_node.assert_not_called()


class TestExceptionIsolation:
    def test_recompute_exception_does_not_propagate(self) -> None:
        cache = MagicMock()
        cache.recompute_for_node.side_effect = RuntimeError("boom")
        node_registry = MagicMock()
        node_registry.get.return_value = MagicMock()
        ctx_service = MagicMock()
        ctx_service.build_for_node.return_value = {}
        settings_service = MagicMock()
        settings_service.get_view_model_cache_enabled.return_value = True
        handler = make_write_recompute_handler(
            cache=cache,
            node_registry=node_registry,
            context_service=ctx_service,
            settings_service=settings_service,
            watched_properties=_WATCHED,
        )
        # Must not raise — the write path stays intact.
        handler("dev-1", "envsns", "sample_interval", 30)
        cache.recompute_for_node.assert_called_once()
