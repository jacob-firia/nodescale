# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for diagnostic error handler functions."""

import time
from typing import Any

import pytest

pytestmark = pytest.mark.unit


def _make_store_with_errors() -> Any:
    """Create an ErrorStore with sample errors for testing."""
    from src.core.observability.error_record import ErrorRecord
    from src.core.observability.severity import Severity
    from src.infrastructure.errors.error_store import ErrorStore

    store = ErrorStore(capacity=100)
    store.record(
        ErrorRecord(
            timestamp=time.time() - 10,
            error_code="NOT_FOUND",
            severity=Severity.LOW,
            component="nodes",
            message="Node not found",
        )
    )
    store.record(
        ErrorRecord(
            timestamp=time.time() - 5,
            error_code="INTERNAL",
            severity=Severity.HIGH,
            component="firmware",
            message="Update failed",
        )
    )
    store.record(
        ErrorRecord(
            timestamp=time.time(),
            error_code="CRITICAL_FAIL",
            severity=Severity.CRITICAL,
            component="mesh",
            message="Mesh service crashed",
        )
    )
    return store


class TestHandleErrors:
    """Tests for the 'errors' diag command handler."""

    def test_default_returns_all(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        store = _make_store_with_errors()
        result = handle_errors(store, [])

        assert result["count"] == 3
        assert len(result["errors"]) == 3
        # Newest first
        assert result["errors"][0]["error_code"] == "CRITICAL_FAIL"

    def test_limit_arg(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        store = _make_store_with_errors()
        result = handle_errors(store, ["1"])

        assert result["count"] == 1

    def test_component_filter(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        store = _make_store_with_errors()
        result = handle_errors(store, ["--component=firmware"])

        assert result["count"] == 1
        assert result["errors"][0]["component"] == "firmware"

    def test_severity_filter(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        store = _make_store_with_errors()
        result = handle_errors(store, ["--severity=HIGH"])

        assert result["count"] == 2
        assert all(r["severity"] in ("HIGH", "CRITICAL") for r in result["errors"])

    def test_invalid_severity(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        store = _make_store_with_errors()
        result = handle_errors(store, ["--severity=BOGUS"])

        assert "error" in result
        assert "valid" in result

    def test_none_store(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_errors

        result = handle_errors(None, [])
        assert "error" in result


class TestHandleErrorStats:
    """Tests for the 'error-stats' diag command handler."""

    def test_returns_stats(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_error_stats

        store = _make_store_with_errors()
        result = handle_error_stats(store)

        assert result["total_errors"] == 3
        assert "by_component" in result

    def test_none_store(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_error_stats

        result = handle_error_stats(None)
        assert "error" in result


class TestHandleErrorRate:
    """Tests for the 'error-rate' diag command handler."""

    def test_returns_rates(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_error_rate

        store = _make_store_with_errors()
        result = handle_error_rate(store)

        assert "rates" in result

    def test_none_store(self) -> None:
        from src.core.observability.use_cases.diag_handlers import handle_error_rate

        result = handle_error_rate(None)
        assert "error" in result
