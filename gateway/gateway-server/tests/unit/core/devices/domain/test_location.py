# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Boundary Test: Canonical layer exports.

Validates the architectural boundary — key types, constants, and exceptions
are importable from their canonical core layer locations (there are no
domain/ or application/ trees).
"""

import pytest


@pytest.mark.unit
class TestNodeBarrelExports:
    """Validate key symbols are importable from canonical layers."""

    def test_node_service_importable(self) -> None:
        """NodeService should be importable from src.core.devices.use_cases.node_service"""
        try:
            from src.core.devices.use_cases.node_service import NodeService

            assert hasattr(NodeService, "__init__"), "NodeService should be a proper class"

        except ImportError as e:
            pytest.fail(f"Cannot import NodeService from canonical path: {e}")

    def test_node_constants_importable(self) -> None:
        """Node constants should be importable from src.core.devices.constants.node_constants"""
        try:
            from src.core.devices.constants.node_constants import (
                STATUS_ALARM,
                STATUS_OFFLINE,
                STATUS_ONLINE,
            )

            # Verify they're actual values
            assert isinstance(STATUS_ONLINE, str)
            assert isinstance(STATUS_OFFLINE, str)
            assert isinstance(STATUS_ALARM, str)

        except ImportError as e:
            pytest.fail(f"Cannot import constants from canonical path: {e}")

    def test_node_exceptions_importable(self) -> None:
        """Node exceptions should be importable from src.core.devices.exceptions"""
        try:
            from src.core.devices.exceptions import (
                NodeAlreadyExistsError,
                NodeCommissioningError,
                NodeDecommissioningError,
                NodeNotFoundError,
            )

            # Verify they're exception classes
            assert issubclass(NodeNotFoundError, Exception)
            assert issubclass(NodeAlreadyExistsError, Exception)
            assert issubclass(NodeCommissioningError, Exception)
            assert issubclass(NodeDecommissioningError, Exception)

        except ImportError as e:
            pytest.fail(f"Cannot import exceptions from canonical path: {e}")
