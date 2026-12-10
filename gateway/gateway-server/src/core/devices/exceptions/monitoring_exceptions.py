# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Monitoring feature exceptions.

These are business-layer exceptions. The API layer will catch these
and convert them to appropriate HTTP responses.
"""


class MonitoringError(Exception):
    """Base exception for monitoring operations."""


class MetricsCollectionError(MonitoringError):
    """Error collecting metrics from system or devices."""

    def __init__(self, source: str, reason: str):
        self.source = source
        self.reason = reason
        super().__init__(f"Failed to collect metrics from {source}: {reason}")


class HealthCheckError(MonitoringError):
    """Health check failed for a service or component."""

    def __init__(self, component: str, reason: str):
        self.component = component
        self.reason = reason
        super().__init__(f"Health check failed for {component}: {reason}")
