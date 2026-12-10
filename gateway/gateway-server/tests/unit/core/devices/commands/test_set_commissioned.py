# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""`set_commissioned` is the single audited path for commissioned state.

Every caller that changes this flag — the wizard, bulk commissioning, the dev
routes — goes through one call. These tests pin what that call guarantees, so a
new caller inherits all of it rather than reimplementing some of it.

The mesh write itself is stubbed — its own behaviour is covered where it lives.
What matters here is that it is called at all, with the right property and
attribution, and in the right order relative to the record change.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.records import NodeConfig
from src.core.devices.schemas.commands_responses import SetDevicePropertiesResponse
from src.core.devices.use_cases.commands.set_commissioned import set_commissioned
from src.core.observability.use_cases.source_taxonomy import SourceKind, SourceSubsystem
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

_NODE = "node-1"
_DEVICE = "AA:BB:CC:DD:EE:FF"
_ACTOR = "operator@example.com"
_SOURCE = (SourceKind.OPERATOR, SourceSubsystem.COMMISSIONING_WIZARD)

_WRITE_PATH = "src.core.devices.use_cases.commands.set_commissioned.set_device_properties"


def _make_store(**overrides: Any) -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(
        NodeConfig,
        _NODE,
        NodeConfig(
            node_id=_NODE,
            device_id=_DEVICE,
            name="Row 12",
            **overrides,
        ),
        source="test_setup",
    )
    return store


def _accepted(status: str = "queued") -> SetDevicePropertiesResponse:
    return SetDevicePropertiesResponse(
        status=status,  # type: ignore[arg-type]
        applied_properties={COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}},
        failed_properties={},
    )


def test_commissioning_writes_the_flag_to_the_device() -> None:
    """The point of the property: the device is told, not just the record."""
    store = _make_store()

    with patch(_WRITE_PATH, return_value=_accepted()) as write:
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=True,
            actor=_ACTOR,
            source=_SOURCE,
        )

    properties = write.call_args.args[3]
    assert properties == {COMMISSIONED_FEATURE_SET: {COMMISSIONED_PROPERTY: True}}
    assert write.call_args.kwargs["source"] == _SOURCE
    assert write.call_args.kwargs["source_actor"] == _ACTOR


def test_commissioning_stamps_the_record_with_who_and_when() -> None:
    store = _make_store()

    with patch(_WRITE_PATH, return_value=_accepted()):
        result = set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=True,
            actor=_ACTOR,
            source=_SOURCE,
        )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    assert config.commissioned_by == _ACTOR
    assert config.commissioned_at is not None
    assert result.commissioned_at == config.commissioned_at


def test_withdrawing_service_clears_the_stamp() -> None:
    """The stamp follows the withdrawal rather than outliving it."""
    store = _make_store(commissioned_at=1_700_000_000.0, commissioned_by="someone")

    with patch(_WRITE_PATH, return_value=_accepted("queued")):
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=False,
            actor=_ACTOR,
            source=_SOURCE,
        )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    assert config.commissioned_at is None
    assert config.commissioned_by is None


def test_withdrawing_service_keeps_everything_else() -> None:
    """Decommission is administrative, not destructive."""
    store = _make_store(
        nv_config={"envsns": {"sample_interval": 10}},
        feature_mask=0x39,
    )

    with patch(_WRITE_PATH, return_value=_accepted()):
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=False,
            actor=_ACTOR,
            source=_SOURCE,
        )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    assert config.name == "Row 12"
    assert config.nv_config == {"envsns": {"sample_interval": 10}}
    assert config.feature_mask == 0x39


@pytest.mark.parametrize(
    ("commissioned", "expected_action"),
    [(True, "commission_node"), (False, "decommission_node")],
)
def test_both_directions_write_an_audit_row_naming_the_actor(commissioned: bool, expected_action: str) -> None:
    """Either direction leaves an audit row naming who ran it."""
    store = _make_store()
    audit = MagicMock()

    with patch(_WRITE_PATH, return_value=_accepted()):
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=commissioned,
            actor=_ACTOR,
            source=_SOURCE,
            audit_log=audit,
        )

    audit.write.assert_called_once()
    kwargs = audit.write.call_args.kwargs
    assert kwargs["action"] == expected_action
    assert kwargs["target"] == _NODE
    assert kwargs["user"] == _ACTOR
    assert kwargs["details"]["commissioned"] is commissioned


def test_a_reason_reaches_the_audit_row() -> None:
    store = _make_store()
    audit = MagicMock()

    with patch(_WRITE_PATH, return_value=_accepted()):
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=False,
            actor=_ACTOR,
            source=_SOURCE,
            audit_log=audit,
            reason="row rebuilt, awaiting recalibration",
        )

    assert audit.write.call_args.kwargs["details"]["reason"] == "row rebuilt, awaiting recalibration"


def test_an_unknown_node_raises_and_writes_nothing() -> None:
    store = Store()
    store.register(NodeConfig)
    audit = MagicMock()

    with patch(_WRITE_PATH) as write, pytest.raises(NodeNotFoundError):
        set_commissioned(
            store,
            MagicMock(),
            "wp-missing",
            commissioned=True,
            actor=_ACTOR,
            source=_SOURCE,
            audit_log=audit,
        )

    write.assert_not_called()
    audit.write.assert_not_called()


def test_a_refused_device_write_still_records_the_operator_decision() -> None:
    """The flag gates auto-tracking, and RW_NV delivery retries until it lands.

    Dropping the operator's decision because the device is dark right now would
    mean commissioning silently failed; the honest answer is "in service, still
    syncing", which is what the reported status is for.
    """
    store = _make_store()
    refused = SetDevicePropertiesResponse(
        status="failed",
        applied_properties={},
        failed_properties={"_node": ["device is offline"]},
    )

    with patch(_WRITE_PATH, return_value=refused):
        result = set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=True,
            actor=_ACTOR,
            source=_SOURCE,
        )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    assert config.commissioned_at is not None
    assert result.device_write_status == "failed"
    assert result.device_write_failures == {"_node": ["device is offline"]}


def test_a_raising_device_write_leaves_the_record_untouched() -> None:
    """A hard stop (a detached device) must not half-commission anything."""
    store = _make_store()

    with patch(_WRITE_PATH, side_effect=RuntimeError("detached")), pytest.raises(RuntimeError):
        set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=True,
            actor=_ACTOR,
            source=_SOURCE,
        )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    assert config.commissioned_at is None
    assert config.commissioned_by is None


def test_no_audit_sink_is_not_an_error() -> None:
    """The dev/test routes legitimately have none."""
    store = _make_store()

    with patch(_WRITE_PATH, return_value=_accepted()):
        result = set_commissioned(
            store,
            MagicMock(),
            _NODE,
            commissioned=True,
            actor="dev-route",
            source=(SourceKind.SYSTEM, SourceSubsystem.BULK_COMMISSIONING),
        )

    assert result.commissioned is True


def _mesh_with_offline_node() -> Any:
    """A mesh whose node is dark, so the RW_NV write queues into nv_config.

    Mirrors the production chain: PropertySyncManager returns a sync state with
    syncStatus='offline' rather than a MagicMock, which the response schema
    would reject.
    """
    from src.mesh import ConnectionStatus

    mesh = MagicMock()
    node = MagicMock()
    node.status = ConnectionStatus.OFFLINE
    mesh.get_node.return_value = node
    mesh.set_desired_property.return_value = {
        "desired": True,
        "syncStatus": "offline",
        "autoCaptured": False,
        "queuedAt": None,
        "sentAt": None,
        "errorMessage": None,
    }
    return mesh


def test_the_record_write_does_not_clobber_the_queued_goal() -> None:
    """The one test here that does not stub the mesh write.

    Every other test patches `_WRITE_PATH`, which hid this: the device write
    merges `commissioned` into the config's `nv_config` and puts the config, so
    the record update that follows has to be built from the config as it is
    *after* that put. Built from the snapshot taken before it, the put wrote the
    pre-merge config back over the merge and the queued goal vanished — leaving
    an offline device marked commissioned in the record with nothing to replay
    when it rejoined, which is the exact split commissioning must not allow.
    """
    store = _make_store()

    result = set_commissioned(
        store,
        _mesh_with_offline_node(),
        _NODE,
        commissioned=True,
        actor=_ACTOR,
        source=_SOURCE,
    )

    config = store.get(NodeConfig, _NODE)
    assert config is not None
    # Both facts survive the same call.
    assert config.commissioned_at is not None
    assert config.nv_config[COMMISSIONED_FEATURE_SET][COMMISSIONED_PROPERTY] is True
    assert result.device_write_status == "queued"
