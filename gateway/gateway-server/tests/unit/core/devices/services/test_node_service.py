# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""
Unit tests for NodeService.

The service writes NodeConfig fields ONLY through the in-memory Store.
Audit log writes go through the audit log port; the readings a pack's
commissioning request adds go through the writer that pack provides, when one
does. These tests assert on those collaborator interactions instead of
touching SQLAlchemy.

Completing the wizard now also writes `node.commissioned` to the device
through `set_commissioned`. The mesh write itself is stubbed here — delivery is
covered where it lives — so these tests stay about what the service owns.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock, patch

import pytest

from src.core.devices.exceptions import (
    NodeDecommissioningError,
    NodeNotFoundError,
)
from src.core.devices.records import NodeConfig
from src.core.devices.schemas.commands_responses import SetDevicePropertiesResponse
from src.core.devices.use_cases.node_service import NodeService
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


@pytest.fixture(autouse=True)
def stub_device_write() -> Iterator[MagicMock]:
    """Accept the commissioned-flag write without a real mesh."""
    with patch(
        "src.core.devices.use_cases.commands.set_commissioned.set_device_properties",
        return_value=SetDevicePropertiesResponse(
            status="queued",
            applied_properties={NODE_SET: {"commissioned": True}},
            failed_properties={},
        ),
    ) as write:
        yield write


def _make_store() -> Store:
    store = Store()
    store.register(NodeConfig)
    return store


def _make_config(
    node_id: str = "node-1",
    *,
    device_id: str = "aa:bb:cc:dd:ee:ff",
    name: str = "Device 1",
    is_detached: bool = False,
) -> NodeConfig:
    return NodeConfig(
        node_id=node_id,
        device_id=device_id,
        name=name,
        is_detached=is_detached,
    )


class _ProbeReadings:
    """A pack's calibration writer: it keeps a probe's zero offset."""

    def __init__(self) -> None:
        self.written: list[tuple[str, str, dict[str, Any]]] = []

    def audit_details(self, readings: Mapping[str, Any]) -> Mapping[str, Any]:
        return {"probe_offset": readings.get("probe_offset_c")}

    def write_readings(self, node_id: str, *, commissioned_by: str, readings: Mapping[str, Any]) -> None:
        self.written.append((node_id, commissioned_by, dict(readings)))


def _make_service(
    store: Store | None = None,
    *,
    audit_log_repo: MagicMock | None = None,
    calibration_repo: MagicMock | None = None,
    mesh_service: MagicMock | None = None,
) -> tuple[NodeService, MagicMock, MagicMock]:
    audit = audit_log_repo or MagicMock()
    calib = calibration_repo or MagicMock()
    service = NodeService(
        store=store or _make_store(),
        audit_log_repo=audit,
        calibration_repo=calib,
        mesh_service=mesh_service or MagicMock(),
    )
    return service, audit, calib


@pytest.mark.unit
class TestNodeServiceCreation:
    """Test NodeService initialization."""

    def test_create_service(self) -> None:
        store = _make_store()
        audit = MagicMock()
        calib = MagicMock()
        service = NodeService(
            store=store,
            audit_log_repo=audit,
            calibration_repo=calib,
            mesh_service=MagicMock(),
        )
        assert service._store is store
        assert service._audit_log_repo is audit
        assert service._calibration_repo is calib


@pytest.mark.unit
class TestDecommissionNode:
    def test_removes_config_from_store_and_writes_audit(self) -> None:
        """The audit action says *delete*, because that is what this does.

        Taking a device out of service without destroying it writes
        ``decommission_node`` from ``set_commissioned``; a log reader has
        to be able to tell the two apart.
        """
        store = _make_store()
        config = _make_config()
        store.put(NodeConfig, config.node_id, config)
        service, audit, _ = _make_service(store=store)

        service.decommission_node("node-1", decommissioned_by="alice")

        assert store.get(NodeConfig, "node-1") is None
        audit.write.assert_called_once()
        kwargs = audit.write.call_args.kwargs
        assert kwargs["action"] == "delete_node"
        assert kwargs["target"] == "node-1"
        assert kwargs["user"] == "alice"
        assert kwargs["details"]["device_id"] == config.device_id

    def test_raises_when_node_not_found(self) -> None:
        service, audit, _ = _make_service()
        with pytest.raises(NodeNotFoundError):
            service.decommission_node("nonexistent")
        audit.write.assert_not_called()

    def test_wraps_unexpected_errors_in_decommissioning_error(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        audit = MagicMock()
        audit.write.side_effect = RuntimeError("boom")
        service, _, _ = _make_service(store=store, audit_log_repo=audit)

        with pytest.raises(NodeDecommissioningError):
            service.decommission_node("node-1")


@pytest.mark.unit
class TestCommissionNodeComplete:
    def test_updates_config_and_writes_audit(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        service, audit, calib = _make_service(store=store)

        when = service.commission_node_complete(
            "node-1",
            commissioned_by="alice",
            device_name="Sensor A",
        )

        updated = store.get(NodeConfig, "node-1")
        assert updated is not None
        assert updated.name == "Sensor A"
        assert updated.commissioned_at == pytest.approx(when.timestamp())
        # No readings supplied
        calib.write_readings.assert_called_once_with("node-1", commissioned_by="alice", readings={})
        # Audit log written
        audit.write.assert_called_once()
        assert audit.write.call_args.kwargs["action"] == "commission_node"
        assert audit.write.call_args.kwargs["target"] == "node-1"

    def test_hands_the_readings_to_the_pack_writer(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        writer = _ProbeReadings()
        service = NodeService(
            store=store, audit_log_repo=MagicMock(), calibration_repo=writer, mesh_service=MagicMock()
        )

        service.commission_node_complete("node-1", commissioned_by="alice", readings={"probe_offset_c": 0.5})

        assert writer.written == [("node-1", "alice", {"probe_offset_c": 0.5})]

    def test_tells_the_device_it_is_commissioned(self, stub_device_write: MagicMock) -> None:
        """Commissioning is device-visible state now, not a gateway-only flag.

        Without this write the wizard would leave the gateway believing a device
        is in service while the device itself never heard about it, which is the
        gap the RW_NV property exists to close.
        """
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        service, _, _ = _make_service(store=store)

        service.commission_node_complete("node-1", commissioned_by="alice")

        stub_device_write.assert_called_once()
        assert stub_device_write.call_args.args[3] == {NODE_SET: {"commissioned": True}}
        assert stub_device_write.call_args.kwargs["source_actor"] == "alice"

    def test_the_audit_row_carries_what_the_pack_writer_records(self) -> None:
        """One row per commissioning, with the wizard's detail on it."""
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        audit = MagicMock()
        service = NodeService(
            store=store, audit_log_repo=audit, calibration_repo=_ProbeReadings(), mesh_service=MagicMock()
        )

        service.commission_node_complete(
            "node-1",
            commissioned_by="alice",
            device_name="Sensor A",
            readings={"probe_offset_c": 0.5},
        )

        audit.write.assert_called_once()
        details = audit.write.call_args.kwargs["details"]
        assert details["device_name"] == "Sensor A"
        assert details["probe_offset"] == 0.5
        assert details["commissioned"] is True

    def test_with_no_calibration_writer_it_still_commissions(self) -> None:
        """A product whose packs provide no calibration writer records no reading."""
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config())
        audit = MagicMock()
        service = NodeService(store=store, audit_log_repo=audit, calibration_repo=None, mesh_service=MagicMock())

        service.commission_node_complete("node-1", commissioned_by="alice", readings={"probe_offset_c": 0.5})

        details = audit.write.call_args.kwargs["details"]
        assert "probe_offset" not in details
        assert details["device_name"] == "Device 1"
        config = store.get(NodeConfig, "node-1")
        assert config is not None
        assert config.commissioned_at is not None

    def test_raises_when_node_not_found(self) -> None:
        service, audit, _ = _make_service()
        with pytest.raises(NodeNotFoundError):
            service.commission_node_complete("nope")
        audit.write.assert_not_called()


@pytest.mark.unit
class TestUpdateNodeName:
    def test_updates_name(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config(name="Old"))
        service, audit, _ = _make_service(store=store)

        service.update_node_name("node-1", "New")

        updated = store.get(NodeConfig, "node-1")
        assert updated is not None
        assert updated.name == "New"
        details = audit.write.call_args.kwargs["details"]
        assert details["previous_name"] == "Old"
        assert details["new_name"] == "New"

    def test_raises_when_node_not_found(self) -> None:
        service, _, _ = _make_service()
        with pytest.raises(NodeNotFoundError):
            service.update_node_name("nope", "X")


@pytest.mark.unit
class TestUpdateNodeDetached:
    def test_toggles_is_detached(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config(is_detached=False))
        service, audit, _ = _make_service(store=store)

        service.update_node_detached("node-1", is_detached=True)

        updated = store.get(NodeConfig, "node-1")
        assert updated is not None
        assert updated.is_detached is True
        details = audit.write.call_args.kwargs["details"]
        assert details["previous_is_detached"] is False
        assert details["new_is_detached"] is True

    def test_raises_when_node_not_found(self) -> None:
        service, _, _ = _make_service()
        with pytest.raises(NodeNotFoundError):
            service.update_node_detached("nope", is_detached=True)


@pytest.mark.unit
class TestReadHelpers:
    def test_get_node_by_id_returns_config(self) -> None:
        store = _make_store()
        cfg = _make_config()
        store.put(NodeConfig, cfg.node_id, cfg)
        service, _, _ = _make_service(store=store)

        result = service.get_node_by_id(cfg.node_id)
        assert result is cfg

    def test_get_node_by_id_returns_none(self) -> None:
        service, _, _ = _make_service()
        assert service.get_node_by_id("missing") is None

    def test_check_duplicate_name_finds_match(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config(name="alpha"))
        service, _, _ = _make_service(store=store)
        assert service.check_duplicate_name("ALPHA") is True
        assert service.check_duplicate_name("beta") is False

    def test_check_duplicate_name_excludes_self(self) -> None:
        store = _make_store()
        store.put(NodeConfig, "node-1", _make_config(name="alpha"))
        service, _, _ = _make_service(store=store)
        assert service.check_duplicate_name("alpha", exclude_node_id="node-1") is False
