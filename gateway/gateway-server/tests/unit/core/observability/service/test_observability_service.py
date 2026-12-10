# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for ObservabilityService."""

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.observability.use_cases.observability_service import (
    LogQueryParams,
    ObservabilityService,
)


@pytest.fixture
def traffic_logger() -> Any:
    """Create a mock CoAPTrafficLogger."""
    mock = MagicMock()
    mock.get_entries.return_value = ([], 0, False)
    return mock


@pytest.fixture
def performance_monitor() -> Any:
    """Create a mock PerformanceMonitor."""
    mock = MagicMock()
    mock.get_entries.return_value = ([], 0, False)
    return mock


@pytest.fixture
def service(traffic_logger: Any, performance_monitor: Any) -> Any:
    """Create an ObservabilityService with mock buffers."""
    return ObservabilityService(
        traffic_logger=traffic_logger,
        performance_monitor=performance_monitor,
    )


class TestObservabilityService:
    """Test ObservabilityService."""

    def test_query_traffic_logs_empty(self, service: Any, traffic_logger: Any) -> None:
        """Returns empty result when no traffic logs."""
        params = LogQueryParams()
        result = service.query_traffic_logs(params)

        assert result.logs == []
        assert result.total_count == 0
        assert result.has_more is False
        traffic_logger.get_entries.assert_called_once()

    def test_query_traffic_logs_with_entries(self, service: Any, traffic_logger: Any) -> None:
        """Returns entries from traffic logger buffer."""
        entries = [{"ts": "2024-01-01", "type": "req", "uri": "/test"}]
        traffic_logger.get_entries.return_value = (entries, 1, False)

        params = LogQueryParams(limit=10)
        result = service.query_traffic_logs(params)

        assert len(result.logs) == 1
        assert result.total_count == 1
        assert result.has_more is False

    def test_query_traffic_logs_passes_params(self, service: Any, traffic_logger: Any) -> None:
        """Passes query params through to traffic logger."""
        traffic_logger.get_entries.return_value = ([], 0, False)

        params = LogQueryParams(
            limit=50,
            offset=10,
            log_type="req",
            uri="/api",
            since="2024-01-01T00:00:00+00:00",
            order="asc",
        )
        service.query_traffic_logs(params)

        traffic_logger.get_entries.assert_called_once_with(
            limit=50,
            offset=10,
            log_type="req",
            uri="/api",
            since="2024-01-01T00:00:00+00:00",
            order="asc",
        )

    def test_query_mesh_stats_empty(self, service: Any, performance_monitor: Any) -> None:
        """Returns empty result when no mesh stats."""
        params = LogQueryParams()
        result = service.query_mesh_stats(params)

        assert result.logs == []
        assert result.total_count == 0
        assert result.has_more is False
        performance_monitor.get_entries.assert_called_once()

    def test_query_mesh_stats_with_entries(self, service: Any, performance_monitor: Any) -> None:
        """Returns entries from performance monitor buffer."""
        entries = [{"ts": "2024-01-01", "latency_p50": 12.5}]
        performance_monitor.get_entries.return_value = (entries, 1, False)

        params = LogQueryParams(limit=25)
        result = service.query_mesh_stats(params)

        assert len(result.logs) == 1
        assert result.total_count == 1
        assert result.has_more is False

    def test_query_mesh_stats_passes_params(self, service: Any, performance_monitor: Any) -> None:
        """Passes query params through to performance monitor."""
        performance_monitor.get_entries.return_value = ([], 0, False)

        params = LogQueryParams(limit=100, offset=5, order="desc")
        service.query_mesh_stats(params)

        performance_monitor.get_entries.assert_called_once_with(
            limit=100,
            offset=5,
            order="desc",
        )

    def test_query_traffic_logs_has_more(self, service: Any, traffic_logger: Any) -> None:
        """Reports has_more when buffer indicates more entries."""
        traffic_logger.get_entries.return_value = ([{"ts": "1"}], 10, True)

        params = LogQueryParams(limit=1)
        result = service.query_traffic_logs(params)

        assert result.has_more is True
        assert result.total_count == 10
