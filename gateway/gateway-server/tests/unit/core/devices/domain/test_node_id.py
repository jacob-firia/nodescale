# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeId and DeviceId NewType primitives."""

import pytest

from src.core.devices import (
    make_device_id,
    make_node_id,
)

pytestmark = pytest.mark.unit


class TestNodeId:
    """Tests for NodeId NewType and factory function."""

    def test_valid_creation_returns_correct_type(self) -> None:
        wid = make_node_id("node-001")
        assert wid == "node-001"
        assert isinstance(wid, str)

    def test_empty_string_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            make_node_id("")

    def test_whitespace_only_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            make_node_id("   ")

    def test_whitespace_with_tabs_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            make_node_id("\t\n ")


class TestDeviceId:
    """Tests for DeviceId NewType and factory function."""

    def test_valid_creation_returns_correct_type(self) -> None:
        did = make_device_id("AA:BB:CC:DD:EE:FF")
        assert did == "AA:BB:CC:DD:EE:FF"
        assert isinstance(did, str)

    def test_empty_string_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            make_device_id("")

    def test_whitespace_only_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="cannot be empty"):
            make_device_id("   ")
