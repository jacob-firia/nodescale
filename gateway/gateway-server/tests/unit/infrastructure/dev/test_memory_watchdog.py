# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for memory watchdog."""

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.infrastructure.dev.memory_watchdog import MemoryStatus, check_memory

pytestmark = pytest.mark.unit


class TestCheckMemory:
    """Test the synchronous memory check function."""

    @patch("src.infrastructure.dev.memory_watchdog.psutil.Process")
    def test_returns_memory_status(self, mock_process_cls: Any) -> None:
        mock_proc = MagicMock()
        mock_proc.memory_info.return_value = MagicMock(rss=256 * 1024 * 1024)  # 256 MB
        mock_process_cls.return_value = mock_proc

        status = check_memory(budget_mb=512)

        assert isinstance(status, MemoryStatus)
        assert status.rss_mb == pytest.approx(256.0, abs=0.1)
        assert status.budget_mb == 512
        assert status.usage_pct == pytest.approx(50.0, abs=0.1)
        assert status.warning is False
        assert status.critical is False

    @patch("src.infrastructure.dev.memory_watchdog.psutil.Process")
    def test_warning_at_80_percent(self, mock_process_cls: Any) -> None:
        mock_proc = MagicMock()
        mock_proc.memory_info.return_value = MagicMock(rss=420 * 1024 * 1024)  # 420 MB
        mock_process_cls.return_value = mock_proc

        status = check_memory(budget_mb=512)

        assert status.warning is True
        assert status.critical is False

    @patch("src.infrastructure.dev.memory_watchdog.psutil.Process")
    def test_critical_at_budget(self, mock_process_cls: Any) -> None:
        mock_proc = MagicMock()
        mock_proc.memory_info.return_value = MagicMock(rss=520 * 1024 * 1024)  # 520 MB
        mock_process_cls.return_value = mock_proc

        status = check_memory(budget_mb=512)

        assert status.warning is True
        assert status.critical is True

    @patch("src.infrastructure.dev.memory_watchdog.psutil.Process")
    def test_handles_psutil_error(self, mock_process_cls: Any) -> None:
        mock_process_cls.side_effect = Exception("No such process")

        status = check_memory(budget_mb=512)

        assert status.rss_mb == 0.0
        assert status.warning is False
        assert status.critical is False
