# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for make_app_write_refused_handler (app.wrRefused).

The handler reads the set key, code and sequence a node's application reports, and on a
new sequence tags that set's sent, unechoed writes in the device's sync
manager. A sequence that goes back means the node restarted: the refusals are
forgotten and the values sent again.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.handlers.app_write_refused_handler import (
    decode_wr_refused,
    make_app_write_refused_handler,
)
from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:01"
ENVSNS_KEY = 64  # the reference application's set


class _Nodes:
    def __init__(self) -> None:
        self.app: dict[str, Any] = {}

    def get(self, device_id: str) -> Any:
        node = MagicMock()
        node.get_feature_data.side_effect = lambda name: dict(self.app) if name == "app" else None
        return node


class _Commands:
    def __init__(self, manager: PropertySyncManager | None) -> None:
        self.manager = manager

    def get_existing_sync_manager(self, device_id: str) -> PropertySyncManager | None:
        return self.manager


def _poll(raw: dict[str, dict[str, Any]] | None) -> PollResult:
    return PollResult(
        device_id=MAC,
        success=True,
        raw_data=raw,
        reason=None,
        connectivity=ConnectivityInfo(
            status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1000.0, uri=None
        ),
    )


def _wr(key: int, code: int, seq: int) -> int:
    return (key << 24) | (code << 16) | seq


def _report(handler: Any, value: int) -> None:
    handler(MagicMock(), _poll({"app": {"wrRefused": value}}))


@pytest.fixture
def nodes() -> _Nodes:
    return _Nodes()


@pytest.fixture
def setup(nodes: _Nodes) -> tuple[PropertySyncManager, Any]:
    manager = PropertySyncManager(MAC)
    manager.set_desired_property("envsns", "temp_high", -30.0)
    manager.mark_properties_delivered({"envsns": {"temp_high": -30.0}})
    handler = make_app_write_refused_handler(_Commands(manager), nodes)  # type: ignore[arg-type]
    return manager, handler


def _code(manager: PropertySyncManager) -> int | None:
    state = manager.get_property_sync_state("envsns", "temp_high")
    assert state is not None
    return state.app_refused_code


def test_decode() -> None:
    assert decode_wr_refused(_wr(4, 2, 7)) == (4, 2, 7)
    assert decode_wr_refused(_wr(255, 255, 0xFFFF)) == (255, 255, 0xFFFF)


class TestHandler:
    def test_a_refusal_tags_the_named_set(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(ENVSNS_KEY, 2, 1))
        assert _code(manager) == 2
        assert manager.get_pending_desired_data() == {}

    def test_another_set_is_untouched(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(6, 2, 1))  # pwr
        assert _code(manager) is None

    def test_none_since_boot_tags_nothing(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, 0)
        assert _code(manager) is None

    def test_a_poll_without_it_changes_nothing(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        handler(MagicMock(), _poll({"envsns": {"temp_high": 0.0}}))
        handler(MagicMock(), _poll(None))
        assert _code(manager) is None

    def test_an_unremembered_code_still_rides(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(ENVSNS_KEY, 255, 1))
        assert _code(manager) == 255
        assert manager.get_pending_desired_data() == {"envsns": {"temp_high": -30.0}}

    def test_a_sequence_that_goes_back_forgets(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(ENVSNS_KEY, 2, 5))
        _report(handler, 0)
        assert _code(manager) is None
        assert manager.get_pending_desired_data() == {"envsns": {"temp_high": -30.0}}

    def test_an_unknown_set_key_is_logged_not_raised(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(200, 2, 1))
        assert _code(manager) is None

    def test_no_sync_manager_is_fine(self) -> None:
        handler = make_app_write_refused_handler(_Commands(None), _Nodes())  # type: ignore[arg-type]
        _report(handler, _wr(ENVSNS_KEY, 2, 1))

    def test_a_sequence_that_wraps_is_a_refusal_not_a_restart(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        _report(handler, _wr(ENVSNS_KEY, 254, 0xFFFF))
        _report(handler, _wr(ENVSNS_KEY, 2, 0))
        assert _code(manager) == 2
        assert manager.get_pending_desired_data() == {}


class TestTheNodeForgets:
    """The node forgets its refusals when it, or its application, starts again."""

    def test_uptime_going_back_forgets_and_reads_the_new_refusal(self, setup: tuple[PropertySyncManager, Any]) -> None:
        """A restarted node can reach the very sequence number last seen."""
        manager, handler = setup
        handler(MagicMock(), _poll({NODE_SET: {"uptime": 5000}, "app": {"wrRefused": _wr(ENVSNS_KEY, 2, 1)}}))
        assert _code(manager) == 2
        manager.mark_properties_delivered({"envsns": {"temp_high": -30.0}})
        handler(MagicMock(), _poll({NODE_SET: {"uptime": 3}, "app": {"wrRefused": _wr(ENVSNS_KEY, 3, 1)}}))
        assert _code(manager) == 3

    def test_uptime_going_back_alone_forgets(self, setup: tuple[PropertySyncManager, Any]) -> None:
        manager, handler = setup
        handler(MagicMock(), _poll({NODE_SET: {"uptime": 5000}, "app": {"wrRefused": _wr(ENVSNS_KEY, 2, 1)}}))
        handler(MagicMock(), _poll({NODE_SET: {"uptime": 3}}))
        assert _code(manager) is None
        assert manager.get_pending_desired_data() == {"envsns": {"temp_high": -30.0}}

    def test_a_new_application_forgets(self, setup: tuple[PropertySyncManager, Any], nodes: _Nodes) -> None:
        """A new application re-arms its checks without the old refusals, and the sequence stays."""
        manager, handler = setup
        nodes.app = {"cur": "envsensor@1.0.0", "hash": "aa", "crashCnt": 0}
        _report(handler, _wr(ENVSNS_KEY, 5, 1))
        assert _code(manager) == 5
        nodes.app = {"cur": "envsensor@1.1.0", "hash": "bb", "crashCnt": 0}
        handler(MagicMock(), _poll({"app": {"cur": "envsensor@1.1.0", "hash": "bb"}}))
        assert _code(manager) is None
        assert manager.get_pending_desired_data() == {"envsns": {"temp_high": -30.0}}

    def test_a_restarted_application_forgets(self, setup: tuple[PropertySyncManager, Any], nodes: _Nodes) -> None:
        manager, handler = setup
        nodes.app = {"cur": "envsensor@1.0.0", "hash": "aa", "crashCnt": 0}
        _report(handler, _wr(ENVSNS_KEY, 253, 1))
        nodes.app = {"cur": "envsensor@1.0.0", "hash": "aa", "crashCnt": 1}
        handler(MagicMock(), _poll({"app": {"crashCnt": 1}}))
        assert _code(manager) is None
