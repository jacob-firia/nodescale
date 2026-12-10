# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Every write of ``fwMainSet`` / ``fwCoprocSet`` leaves one log line.

The line is how a reader finds which actor zeroed ``fwCoprocSet`` on a node,
so it has to fire from the one
place every write passes — the canonical write function — for every path
through it (online, offline-queued, unregistered, single-property), and for
a value of 0 exactly as for any other.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.set_device_properties import (
    set_device_properties,
    set_single_property,
)
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.store.store import Store
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

_LOGGER = "src.core.devices.use_cases.commands.set_device_properties"
_WP_ID = "node-14"
_DEVICE_ID = "AA:BB:CC:DD:EE:14"
_ROLLOUT = (SourceKind.SYSTEM, SourceSubsystem.FIRMWARE_ROLLOUT)


class _FakeNode:
    status = ConnectionStatus.ONLINE


class _FakeMesh:
    """The MeshServicePort methods the write path touches."""

    def __init__(self, node: _FakeNode | None) -> None:
        self._node = node
        self.writes: list[tuple[str, str, Any]] = []

    def node_learned_sets(self, device_id: str) -> dict[str, Any]:
        return {}

    def node_learned_hints(self, device_id: str) -> dict[str, Any]:
        return {}

    def get_node(self, device_id: str) -> _FakeNode | None:
        return self._node

    def get_reported_property(self, device_id: str, fs: str, prop: str) -> Any:
        return None

    def set_desired_property(self, device_id: str, fs: str, prop: str, value: Any, **_: Any) -> dict[str, Any]:
        self.writes.append((fs, prop, value))
        return {"desired": value, "syncStatus": "pending"}

    def request_expedited_poll(self, device_id: str) -> None:
        pass


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _WP_ID,
        NodeConfig(node_id=_WP_ID, device_id=_DEVICE_ID, name=_WP_ID),
        source="test_setup",
    )
    return store


def _fw_set_lines(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == _LOGGER and r.getMessage().startswith("fw*set write:")]


@pytest.fixture
def warnings(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    caplog.set_level(logging.WARNING, logger=_LOGGER)
    return caplog


class TestBatchWrite:
    def test_online_write_of_zero_is_logged_by_name_value_and_caller(self, warnings: pytest.LogCaptureFixture) -> None:
        set_device_properties(
            _store(),
            _FakeMesh(_FakeNode()),
            _WP_ID,
            {NODE_SET: {"fwCoprocSet": 0.0}},
            source=_ROLLOUT,
            request_id="cmd:r-77",
        )
        lines = _fw_set_lines(warnings)
        assert len(lines) == 1
        line = lines[0]
        assert line.levelno == logging.WARNING
        text = line.getMessage()
        assert _WP_ID in text
        assert _DEVICE_ID in text
        assert "node.fwCoprocSet=0.0" in text
        assert "source=system/system.firmware_rollout" in text
        assert "request_id=cmd:r-77" in text

    def test_write_to_unregistered_device_is_still_logged(self, warnings: pytest.LogCaptureFixture) -> None:
        # No registry entry: the write queues to nv_config. The record must not
        # depend on the device being reachable — a write that only lands when a
        # node returns is exactly the kind that is hard to account for later.
        response = set_device_properties(
            _store(), _FakeMesh(None), _WP_ID, {NODE_SET: {"fwMainSet": 7.0}}, source=_ROLLOUT
        )
        assert response.status == "queued"
        assert len(_fw_set_lines(warnings)) == 1
        assert "node.fwMainSet=7.0" in _fw_set_lines(warnings)[0].getMessage()

    def test_each_target_in_a_batch_gets_its_own_line(self, warnings: pytest.LogCaptureFixture) -> None:
        set_device_properties(
            _store(),
            _FakeMesh(_FakeNode()),
            _WP_ID,
            {NODE_SET: {"fwMainSet": 7.0, "fwCoprocSet": 2.0, "ledA1": True}},
            source=_ROLLOUT,
        )
        texts = [r.getMessage() for r in _fw_set_lines(warnings)]
        assert len(texts) == 2
        assert any("fwMainSet=7.0" in t for t in texts)
        assert any("fwCoprocSet=2.0" in t for t in texts)

    def test_batch_without_a_firmware_target_logs_nothing(self, warnings: pytest.LogCaptureFixture) -> None:
        set_device_properties(
            _store(),
            _FakeMesh(_FakeNode()),
            _WP_ID,
            {NODE_SET: {"ledA1": True}, "envsns": {"sample_interval": 30}},
            source=(SourceKind.OPERATOR, SourceSubsystem.PROPERTIES_PAGE),
        )
        assert _fw_set_lines(warnings) == []

    def test_unattributed_write_carries_its_call_stack(self, warnings: pytest.LogCaptureFixture) -> None:
        # When the source cannot say who wrote, the stack is the only witness.
        set_device_properties(_store(), _FakeMesh(_FakeNode()), _WP_ID, {NODE_SET: {"fwCoprocSet": 0.0}})
        [line] = _fw_set_lines(warnings)
        assert "source=unattributed" in line.getMessage()
        assert line.stack_info is not None
        assert "test_fw_set_write_log" in line.stack_info

    def test_attributed_write_carries_no_stack(self, warnings: pytest.LogCaptureFixture) -> None:
        set_device_properties(
            _store(), _FakeMesh(_FakeNode()), _WP_ID, {NODE_SET: {"fwCoprocSet": 2.0}}, source=_ROLLOUT
        )
        [line] = _fw_set_lines(warnings)
        assert line.stack_info is None

    def test_logged_before_validation_so_a_refused_value_is_on_record(self, warnings: pytest.LogCaptureFixture) -> None:
        response = set_device_properties(
            _store(), _FakeMesh(_FakeNode()), _WP_ID, {NODE_SET: {"fwCoprocSet": "not-a-version"}}, source=_ROLLOUT
        )
        assert response.status == "invalid"
        [line] = _fw_set_lines(warnings)
        assert "fwCoprocSet='not-a-version'" in line.getMessage()


class TestSinglePropertyWrite:
    def test_patch_path_is_logged(self, warnings: pytest.LogCaptureFixture) -> None:
        set_single_property(
            _store(),
            _FakeMesh(_FakeNode()),
            _WP_ID,
            NODE_SET,
            "fwCoprocSet",
            0.0,
            source=(SourceKind.OPERATOR, SourceSubsystem.ADVANCED_PROPERTY_PAGE),
            source_actor="bob",
        )
        [line] = _fw_set_lines(warnings)
        text = line.getMessage()
        assert "node.fwCoprocSet=0.0" in text
        assert "source=operator/operator.advanced_property_page" in text
        assert "actor=bob" in text

    def test_other_single_property_logs_nothing(self, warnings: pytest.LogCaptureFixture) -> None:
        set_single_property(
            _store(),
            _FakeMesh(_FakeNode()),
            _WP_ID,
            NODE_SET,
            "ledA1",
            True,
            source=(SourceKind.OPERATOR, SourceSubsystem.ADVANCED_PROPERTY_PAGE),
        )
        assert _fw_set_lines(warnings) == []
