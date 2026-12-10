# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for node exception hierarchy."""

import pytest

from src.core.devices.exceptions import (
    NodeAlreadyExistsError,
    NodeCommissioningError,
    NodeDecommissioningError,
    NodeError,
    NodeNotFoundError,
    NodeOfflineError,
)

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Hierarchy: all exceptions inherit from NodeError
# ---------------------------------------------------------------------------


class TestAllExceptionsInheritFromNodeError:
    """Every node exception must be catchable via NodeError."""

    def test_not_found_inherits(self) -> None:
        assert issubclass(NodeNotFoundError, NodeError)

    def test_already_exists_inherits(self) -> None:
        assert issubclass(NodeAlreadyExistsError, NodeError)

    def test_commissioning_inherits(self) -> None:
        assert issubclass(NodeCommissioningError, NodeError)

    def test_decommissioning_inherits(self) -> None:
        assert issubclass(NodeDecommissioningError, NodeError)

    def test_offline_inherits(self) -> None:
        assert issubclass(NodeOfflineError, NodeError)


# ---------------------------------------------------------------------------
# NodeNotFoundError
# ---------------------------------------------------------------------------


class TestNodeNotFoundError:
    """NodeNotFoundError carries a node_id."""

    def test_stores_node_id(self) -> None:
        err = NodeNotFoundError(node_id="node-42")
        assert err.node_id == "node-42"

    def test_message_includes_node_id(self) -> None:
        err = NodeNotFoundError(node_id="node-99")
        assert "node-99" in str(err)

    def test_positional_arg_still_works(self) -> None:
        err = NodeNotFoundError("node-10")
        assert err.node_id == "node-10"

    def test_caught_by_node_error(self) -> None:
        with pytest.raises(NodeError):
            raise NodeNotFoundError("node-1")


# ---------------------------------------------------------------------------
# NodeAlreadyExistsError
# ---------------------------------------------------------------------------


class TestNodeAlreadyExistsError:
    """NodeAlreadyExistsError carries a device_id."""

    def test_stores_device_id(self) -> None:
        err = NodeAlreadyExistsError(device_id="AA:BB:CC:DD:EE:FF")
        assert err.device_id == "AA:BB:CC:DD:EE:FF"

    def test_message_includes_device_id(self) -> None:
        err = NodeAlreadyExistsError(device_id="11:22:33:44:55:66")
        assert "11:22:33:44:55:66" in str(err)

    def test_positional_arg_still_works(self) -> None:
        err = NodeAlreadyExistsError("FF:EE:DD:CC:BB:AA")
        assert err.device_id == "FF:EE:DD:CC:BB:AA"

    def test_caught_by_node_error(self) -> None:
        with pytest.raises(NodeError):
            raise NodeAlreadyExistsError("some-device")


# ---------------------------------------------------------------------------
# NodeOfflineError
# ---------------------------------------------------------------------------


class TestNodeOfflineError:
    """NodeOfflineError carries a node_id."""

    def test_stores_node_id(self) -> None:
        err = NodeOfflineError(node_id="wp-offline")
        assert err.node_id == "wp-offline"

    def test_message_includes_node_id(self) -> None:
        err = NodeOfflineError(node_id="node-7")
        assert "node-7" in str(err)

    def test_positional_arg_still_works(self) -> None:
        err = NodeOfflineError("wp-pos")
        assert err.node_id == "wp-pos"

    def test_caught_by_node_error(self) -> None:
        with pytest.raises(NodeError):
            raise NodeOfflineError("wp-x")


# ---------------------------------------------------------------------------
# NodeError base class
# ---------------------------------------------------------------------------


class TestNodeErrorBase:
    """NodeError is the aggregate root exception."""

    def test_can_be_raised(self) -> None:
        with pytest.raises(NodeError):
            raise NodeError("generic node error")

    def test_message(self) -> None:
        err = NodeError("something broke")
        assert str(err) == "something broke"

    def test_inherits_from_exception(self) -> None:
        assert issubclass(NodeError, Exception)

    def test_catches_all_subclasses(self) -> None:
        """A single except NodeError block catches every sub-exception."""
        exceptions_to_test = [
            NodeNotFoundError("node-1"),
            NodeAlreadyExistsError("dev-1"),
            NodeCommissioningError("fail"),
            NodeDecommissioningError("fail"),
            NodeOfflineError("node-2"),
        ]
        for exc in exceptions_to_test:
            with pytest.raises(NodeError):
                raise exc
