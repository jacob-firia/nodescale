# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for RCP manager factory function.

Tests the create_rcp_manager() factory logic for correct manager selection.
"""

import importlib.util
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

# Load factory.py + the two adapter modules directly from disk so the test
# patches reach the real symbols inside factory (rather than re-exports).
# src/infrastructure/rcp/ holds the factory and the two adapters. The factory imports the two adapter classes,
# so we have to load those first under the names factory.py expects.
_RCP_DIR = Path(__file__).parent.parent.parent.parent.parent / "src" / "infrastructure" / "rcp"


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Pre-register adapter modules under the names factory.py imports.
systemd_module = _load_module("src.infrastructure.rcp.systemd_rcp", _RCP_DIR / "systemd_rcp.py")
docker_module = _load_module("src.infrastructure.rcp.docker_rcp", _RCP_DIR / "docker_rcp.py")

# Now load the factory; it resolves its imports against the modules above.
rcp_module = _load_module("rcp_module", _RCP_DIR / "factory.py")

create_rcp_manager = rcp_module.create_rcp_manager
RCPManager = systemd_module.RCPManager
RCPManagerContainer = docker_module.RCPManagerContainer


class TestCreateRCPManager:
    """Test RCP manager factory function."""

    def test_auto_detect_returns_container_in_docker(self) -> None:
        """Should return RCPManagerContainer when running in Docker (auto-detect)."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = True

            manager = create_rcp_manager(force_container=None)

            assert isinstance(manager, RCPManagerContainer)
            mock_docker.assert_called_once()

    def test_auto_detect_returns_systemd_outside_docker(self) -> None:
        """Should return RCPManager when not running in Docker (auto-detect)."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = False

            manager = create_rcp_manager(force_container=None)

            assert isinstance(manager, RCPManager)
            mock_docker.assert_called_once()

    def test_force_container_true_returns_container(self) -> None:
        """Should return RCPManagerContainer when force_container=True."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            # Should not call is_running_in_docker() when forced
            manager = create_rcp_manager(force_container=True)

            assert isinstance(manager, RCPManagerContainer)
            mock_docker.assert_not_called()

    def test_force_container_false_returns_systemd(self) -> None:
        """Should return RCPManager when force_container=False."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            # Should not call is_running_in_docker() when forced
            manager = create_rcp_manager(force_container=False)

            assert isinstance(manager, RCPManager)
            mock_docker.assert_not_called()

    def test_force_container_overrides_docker_detection(self) -> None:
        """Should respect force_container even when Docker detected."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = True  # Docker detected

            # Force systemd despite Docker environment
            manager = create_rcp_manager(force_container=False)

            assert isinstance(manager, RCPManager)
            mock_docker.assert_not_called()  # Override should skip detection

    def test_force_systemd_overrides_non_docker_environment(self) -> None:
        """Should respect force_container even outside Docker."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = False  # Not Docker

            # Force container despite non-Docker environment
            manager = create_rcp_manager(force_container=True)

            assert isinstance(manager, RCPManagerContainer)
            mock_docker.assert_not_called()  # Override should skip detection

    def test_default_argument_uses_auto_detect(self) -> None:
        """Should auto-detect when called without arguments."""
        with patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = True

            # Call without arguments (default None)
            manager = create_rcp_manager()

            assert isinstance(manager, RCPManagerContainer)
            mock_docker.assert_called_once()

    def test_logs_correct_manager_type_container(self, caplog: Any) -> None:
        """Should log when using containerized RCP manager."""
        import logging

        with caplog.at_level(logging.INFO), patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = True

            create_rcp_manager()

            assert "Using containerized RCP manager" in caplog.text

    def test_logs_correct_manager_type_systemd(self, caplog: Any) -> None:
        """Should log when using systemd RCP manager."""
        import logging

        with caplog.at_level(logging.INFO), patch("rcp_module._is_running_in_docker") as mock_docker:
            mock_docker.return_value = False

            create_rcp_manager()

            assert "Using systemd RCP manager" in caplog.text
