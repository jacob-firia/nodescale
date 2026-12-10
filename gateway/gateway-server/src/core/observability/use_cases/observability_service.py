# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Observability business logic service."""

import logging
from dataclasses import dataclass
from typing import Any, Optional

from src.mesh import CoAPTrafficLogger, PerformanceMonitor

log = logging.getLogger(__name__)


@dataclass
class LogQueryParams:
    """Parameters for log query."""

    limit: Optional[int] = None
    offset: int = 0
    log_type: Optional[str] = None
    uri: Optional[str] = None
    since: Optional[str] = None
    order: str = "desc"


@dataclass
class LogQueryResult:
    """Result of log query."""

    logs: list[dict[str, Any]]
    total_count: int
    has_more: bool


class ObservabilityService:
    """Service for querying in-memory observability buffers."""

    def __init__(
        self,
        traffic_logger: CoAPTrafficLogger,
        performance_monitor: PerformanceMonitor,
    ):
        self._traffic_logger = traffic_logger
        self._performance_monitor = performance_monitor

    def query_traffic_logs(self, params: LogQueryParams) -> LogQueryResult:
        """Query CoAP traffic log buffer."""
        entries, total, has_more = self._traffic_logger.get_entries(
            limit=params.limit,
            offset=params.offset,
            log_type=params.log_type,
            uri=params.uri,
            since=params.since,
            order=params.order,
        )
        return LogQueryResult(logs=entries, total_count=total, has_more=has_more)

    def query_mesh_stats(self, params: LogQueryParams) -> LogQueryResult:
        """Query mesh performance stats buffer."""
        entries, total, has_more = self._performance_monitor.get_entries(
            limit=params.limit,
            offset=params.offset,
            order=params.order,
        )
        return LogQueryResult(logs=entries, total_count=total, has_more=has_more)
