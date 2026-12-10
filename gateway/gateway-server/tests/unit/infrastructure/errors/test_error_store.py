# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for ErrorStore — bounded in-memory error tracking."""

import time
from typing import Any

import pytest

pytestmark = pytest.mark.unit


class TestRecord:
    """Tests for appending error records."""

    def test_appends_record(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        record = ErrorRecord(
            timestamp=time.time(),
            error_code="TEST_ERROR",
            severity=Severity.LOW,
            component="test",
            message="test error",
        )
        store.record(record)

        recent = store.get_recent()
        assert len(recent) == 1
        assert recent[0]["error_code"] == "TEST_ERROR"

    def test_maxlen_enforcement(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=3)
        for i in range(5):
            store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code=f"ERR_{i}",
                    severity=Severity.LOW,
                    component="test",
                    message=f"error {i}",
                )
            )

        recent = store.get_recent(limit=10)
        assert len(recent) == 3
        # Newest first
        assert recent[0]["error_code"] == "ERR_4"
        assert recent[2]["error_code"] == "ERR_2"

    def test_fifo_eviction(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=2)
        for i in range(3):
            store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code=f"ERR_{i}",
                    severity=Severity.LOW,
                    component="test",
                    message=f"error {i}",
                )
            )

        recent = store.get_recent(limit=10)
        codes = [r["error_code"] for r in recent]
        assert "ERR_0" not in codes
        assert "ERR_1" in codes
        assert "ERR_2" in codes

    def test_total_count_survives_eviction(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=2)
        for _i in range(5):
            store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code="ERR",
                    severity=Severity.LOW,
                    component="test",
                    message="error",
                )
            )

        stats = store.get_stats()
        assert stats["total_errors"] == 5
        assert stats["buffer_size"] == 2


class TestRecordException:
    """Tests for the convenience exception recorder."""

    def test_records_from_exception(self) -> None:
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        try:
            raise ValueError("something went wrong")  # noqa: TRY301
        except ValueError as exc:
            store.record_exception(exc, component="test", severity=Severity.MEDIUM)

        recent = store.get_recent()
        assert len(recent) == 1
        assert recent[0]["error_code"] == "ValueError"
        assert recent[0]["severity"] == "MEDIUM"
        assert "something went wrong" in recent[0]["message"]
        assert len(recent[0]["traceback"]) > 0

    def test_custom_error_code(self) -> None:
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        try:
            raise RuntimeError("boom")  # noqa: TRY301
        except RuntimeError as exc:
            store.record_exception(exc, component="test", severity=Severity.HIGH, error_code="CUSTOM_CODE")

        recent = store.get_recent()
        assert recent[0]["error_code"] == "CUSTOM_CODE"

    def test_message_truncation(self) -> None:
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        long_msg = "x" * 1000
        try:
            raise RuntimeError(long_msg)  # noqa: TRY301
        except RuntimeError as exc:
            store.record_exception(exc, component="test", severity=Severity.LOW)

        recent = store.get_recent()
        assert len(recent[0]["message"]) <= 500


class TestGetRecent:
    """Tests for filtered error retrieval."""

    def _populate(self, store: Any) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity

        records = [
            ErrorRecord(
                timestamp=1.0,
                error_code="E1",
                severity=Severity.LOW,
                component="alpha",
                message="low alpha",
            ),
            ErrorRecord(
                timestamp=2.0,
                error_code="E2",
                severity=Severity.MEDIUM,
                component="beta",
                message="med beta",
            ),
            ErrorRecord(
                timestamp=3.0,
                error_code="E3",
                severity=Severity.HIGH,
                component="alpha",
                message="high alpha",
            ),
            ErrorRecord(
                timestamp=4.0,
                error_code="E4",
                severity=Severity.CRITICAL,
                component="beta",
                message="crit beta",
            ),
        ]
        for r in records:
            store.record(r)

    def test_newest_first(self) -> None:
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        self._populate(store)

        recent = store.get_recent()
        assert recent[0]["error_code"] == "E4"
        assert recent[-1]["error_code"] == "E1"

    def test_limit(self) -> None:
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        self._populate(store)

        recent = store.get_recent(limit=2)
        assert len(recent) == 2
        assert recent[0]["error_code"] == "E4"

    def test_component_filter(self) -> None:
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        self._populate(store)

        recent = store.get_recent(component="alpha")
        assert len(recent) == 2
        assert all(r["component"] == "alpha" for r in recent)

    def test_severity_filter(self) -> None:
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        self._populate(store)

        recent = store.get_recent(min_severity=Severity.HIGH)
        assert len(recent) == 2
        assert all(r["severity"] in ("HIGH", "CRITICAL") for r in recent)

    def test_combined_filters(self) -> None:
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        self._populate(store)

        recent = store.get_recent(component="beta", min_severity=Severity.CRITICAL)
        assert len(recent) == 1
        assert recent[0]["error_code"] == "E4"


class TestGetStats:
    """Tests for aggregate statistics."""

    def test_empty_store(self) -> None:
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=10)
        stats = store.get_stats()
        assert stats["total_errors"] == 0
        assert stats["buffer_size"] == 0
        assert stats["buffer_capacity"] == 10
        assert stats["by_component"] == {}

    def test_counts_by_component_and_code(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=100)
        for _ in range(3):
            store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code="E1",
                    severity=Severity.LOW,
                    component="alpha",
                    message="err",
                )
            )
        for _ in range(2):
            store.record(
                ErrorRecord(
                    timestamp=time.time(),
                    error_code="E2",
                    severity=Severity.HIGH,
                    component="alpha",
                    message="err",
                )
            )

        stats = store.get_stats()
        assert stats["by_component"]["alpha"]["E1"] == 3
        assert stats["by_component"]["alpha"]["E2"] == 2
        assert stats["total_errors"] == 5


class TestGetRates:
    """Tests for error rate computation."""

    def test_errors_within_1m_window(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=100)
        now = time.time()
        # Add errors within last 30 seconds
        for i in range(5):
            store.record(
                ErrorRecord(
                    timestamp=now - i * 5,
                    error_code="E1",
                    severity=Severity.LOW,
                    component="test",
                    message="err",
                )
            )

        rates = store.get_rates()
        assert rates["rates"]["test"]["1m"] == 5
        assert rates["rates"]["test"]["5m"] == 5

    def test_errors_outside_window_excluded(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=100)
        now = time.time()
        # Add error 2 minutes ago (outside 1m window, inside 5m)
        store.record(
            ErrorRecord(
                timestamp=now - 120,
                error_code="E1",
                severity=Severity.LOW,
                component="test",
                message="err",
            )
        )

        rates = store.get_rates()
        assert rates["rates"]["test"]["1m"] == 0
        assert rates["rates"]["test"]["5m"] == 1

    def test_per_component_isolation(self) -> None:
        from src.core.observability.error_record import ErrorRecord
        from src.core.observability.severity import Severity
        from src.infrastructure.errors.error_store import ErrorStore

        store = ErrorStore(capacity=100)
        now = time.time()
        store.record(
            ErrorRecord(
                timestamp=now,
                error_code="E1",
                severity=Severity.LOW,
                component="alpha",
                message="err",
            )
        )
        store.record(
            ErrorRecord(
                timestamp=now,
                error_code="E1",
                severity=Severity.LOW,
                component="beta",
                message="err",
            )
        )

        rates = store.get_rates()
        assert rates["rates"]["alpha"]["1m"] == 1
        assert rates["rates"]["beta"]["1m"] == 1
