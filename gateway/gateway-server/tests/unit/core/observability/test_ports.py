# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.observability.ports."""

from typing import Any, Optional

import pytest

from src.core.observability.error_record import ErrorRecord
from src.core.observability.ports import ErrorStorePort
from src.core.observability.severity import Severity

# ---------------------------------------------------------------------------
# Minimal conforming stubs
# ---------------------------------------------------------------------------


class _MinimalErrorStore:
    def record(self, record: ErrorRecord) -> None:
        del record

    def record_exception(
        self,
        exc: BaseException,
        *,
        component: str,
        severity: Severity,
        error_code: str = "",
        context: Optional[dict[str, Any]] = None,
    ) -> None:
        del exc, component, severity, error_code, context

    def get_recent(
        self,
        limit: int = 50,
        component: Optional[str] = None,
        min_severity: Optional[Severity] = None,
    ) -> list[dict[str, Any]]:
        del limit, component, min_severity
        return []

    def get_stats(self) -> dict[str, Any]:
        return {}

    def get_rates(self) -> dict[str, Any]:
        return {}


# ---------------------------------------------------------------------------
# ErrorStorePort
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestErrorStorePort:
    def test_minimal_stub_satisfies_protocol(self) -> None:
        assert isinstance(_MinimalErrorStore(), ErrorStorePort)

    def test_non_conforming_object_does_not_satisfy_protocol(self) -> None:
        class _Empty:
            pass

        assert not isinstance(_Empty(), ErrorStorePort)

    def test_concrete_error_store_satisfies_protocol(self) -> None:
        """ErrorStore in src.infrastructure.errors satisfies the port."""
        from src.infrastructure.errors.error_store import ErrorStore

        assert isinstance(ErrorStore(), ErrorStorePort)
