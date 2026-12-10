# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node's commissioning checklist: its name, and each setting its spec marks commission."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.core.commissioning.use_cases.queries.get_node_checklist import get_node_checklist, is_discovery_name
from src.core.devices.constants.commissioned_property import COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY
from src.core.devices.records import PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.rules import device_classification
from src.core.devices.rules.device_classification import DeviceKind
from src.core.devices.use_cases.commands.commands_domain import PropertySyncState, SyncStatus
from src.core.devices.use_cases.queries.get_advanced_schema import get_advanced_schema
from src.mesh import PropAccess
from src.mesh.features_desc import NODE_SET


def _node(
    name: str = "N-3",
    *,
    device_type: str | None = "env_sensor",
    commissioned_at: float | None = None,
    **sync: PropertySyncState,
) -> Any:
    return SimpleNamespace(
        node_id="node-aa01",
        device_id="aa01",
        name=name,
        sync_states={"envsns": sync} if sync else {},
        feature_set_names=[NODE_SET, "pwr", "envsns"],
        device_type=device_type,
        commissioned_at=commissioned_at,
    )


#: Kinds a pack might declare: one whose service state moves hardware, and one
#: with no service state. The core's own kind (``env_sensor``) has neither.
_PACK_KINDS = (
    DeviceKind("test_actuator", "testactuator", 1010, in_service_moves_hardware=True),
    DeviceKind("test_gauge", "testgauge", 1020, in_service_toggle=False),
)


@pytest.fixture(autouse=True)
def _pack_kinds(monkeypatch: pytest.MonkeyPatch) -> None:
    for kind in _PACK_KINDS:
        monkeypatch.setitem(device_classification._device_kinds, kind.kind, kind)


def _sync(status: SyncStatus, *, auto_captured: bool = False) -> PropertySyncState:
    return PropertySyncState(desired=60, sync_status=status, access=PropAccess.RW_NV, auto_captured=auto_captured)


def _checklist(node: Any) -> Any:
    return get_node_checklist(node, get_advanced_schema(node, node.node_id))


def _states(node: Any) -> dict[str, str]:
    return {item.label: item.state for item in _checklist(node).items}


def test_a_fresh_node_misses_its_name_and_its_sample_interval() -> None:
    checklist = _checklist(_node())
    assert [(i.kind, i.label, i.state) for i in checklist.items] == [
        ("name", "Name", "missing"),
        ("setting", "Sample interval", "missing"),
        ("in_service", "In service", "missing"),
    ]
    assert checklist.items[1].feature_set == "envsns"
    assert checklist.items[1].property_name == "sample_interval"
    assert checklist.complete is False


def test_a_written_setting_is_pending_until_the_node_reports_it() -> None:
    assert _states(_node(sample_interval=_sync(SyncStatus.PENDING)))["Sample interval"] == "pending"
    assert _states(_node(sample_interval=_sync(SyncStatus.OFFLINE)))["Sample interval"] == "pending"


def test_a_synced_write_is_done() -> None:
    assert _states(_node(sample_interval=_sync(SyncStatus.SYNCED)))["Sample interval"] == "done"


def test_a_value_the_node_only_reported_itself_does_not_count() -> None:
    captured = _sync(SyncStatus.SYNCED, auto_captured=True)
    assert _states(_node(sample_interval=captured))["Sample interval"] == "missing"


def test_a_named_node_with_its_settings_synced_is_complete() -> None:
    checklist = _checklist(_node("Cold room east", commissioned_at=1.0, sample_interval=_sync(SyncStatus.SYNCED)))
    assert checklist.complete is True
    assert {i.state for i in checklist.items} == {"done"}


@pytest.mark.parametrize(
    ("name", "default"),
    [
        ("N-3", True),
        ("node-aa01", True),
        ("aa01", True),
        ("", True),
        ("  ", True),
        (None, True),
        ("Cold room east", False),
        ("N-3b", False),
    ],
)
def test_a_name_discovery_gave_is_not_a_chosen_one(name: str | None, default: bool) -> None:
    assert is_discovery_name(name, "node-aa01", "aa01") is default


def test_a_node_without_a_commission_setting_lists_only_its_name() -> None:
    node = _node()
    node.feature_set_names = [NODE_SET, "pwr"]
    assert [i.kind for i in _checklist(node).items] == ["name", "in_service"]


def _in_service(node: Any) -> Any:
    return next((i for i in _checklist(node).items if i.kind == "in_service"), None)


def test_in_service_is_done_once_the_gateway_record_says_so() -> None:
    assert _in_service(_node(commissioned_at=None)).state == "missing"
    assert _in_service(_node(commissioned_at=1_700_000_000.0)).state == "done"


def test_in_service_names_the_property_only_its_route_writes() -> None:
    # So a client editing settings can leave the service state out of them.
    item = _in_service(_node())
    assert (item.feature_set, item.property_name) == (COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY)


def test_named_and_set_but_not_in_service_is_not_complete() -> None:
    # "In service" is the checklist complete, for every kind that has the state.
    checklist = _checklist(_node("Cold room east", sample_interval=_sync(SyncStatus.SYNCED)))
    assert checklist.complete is False


@pytest.mark.parametrize(
    ("device_type", "action"),
    [
        ("env_sensor", "put-in-service"),  # declares its service state moves no hardware
        ("test_actuator", None),  # declares it does
        (None, None),  # not yet classified: assume it might
        ("a_kind_nobody_declared", None),
    ],
)
def test_an_agent_is_offered_the_action_only_where_it_moves_no_hardware(
    device_type: str | None, action: str | None
) -> None:
    item = _in_service(_node(device_type=device_type))
    assert item is not None
    assert item.action == action


@pytest.mark.parametrize("device_type", ["test_gauge"])
def test_a_kind_without_a_service_state_has_no_in_service_item(device_type: str) -> None:
    assert _in_service(_node(device_type=device_type)) is None


def _stored(status: str | None, *, desired: Any = 60, auto_captured: bool = False) -> PropertySyncSnapshot:
    entry = PropertySyncEntry(desired=desired, reported=desired, sync_status=status, auto_captured=auto_captured)
    return PropertySyncSnapshot(node_id="node-aa01", entries={"envsns": {"sample_interval": entry}})


def _detached_states(node: Any, stored: PropertySyncSnapshot) -> dict[str, str]:
    checklist = get_node_checklist(node, get_advanced_schema(node, node.node_id), stored)
    return {item.label: item.state for item in checklist.items}


def test_a_detached_node_keeps_a_setting_that_synced_before_it_was_detached() -> None:
    assert _detached_states(_node(), _stored(SyncStatus.SYNCED.value))["Sample interval"] == "done"


def test_a_detached_node_shows_a_setting_still_unconfirmed_when_it_was_detached_as_pending() -> None:
    assert _detached_states(_node(), _stored(SyncStatus.PENDING.value))["Sample interval"] == "pending"


@pytest.mark.parametrize(
    "stored",
    [_stored(SyncStatus.SYNCED.value, auto_captured=True), _stored(None, desired=None)],
    ids=["captured from the node", "reported only"],
)
def test_a_stored_value_no_one_chose_does_not_count(stored: PropertySyncSnapshot) -> None:
    assert _detached_states(_node(), stored)["Sample interval"] == "missing"


def test_a_write_made_while_detached_wins_over_the_stored_record() -> None:
    node = _node(sample_interval=_sync(SyncStatus.PENDING))
    assert _detached_states(node, _stored(SyncStatus.SYNCED.value))["Sample interval"] == "pending"


def test_a_captured_live_record_does_not_hide_the_stored_one() -> None:
    node = _node(sample_interval=_sync(SyncStatus.SYNCED, auto_captured=True))
    assert _detached_states(node, _stored(SyncStatus.SYNCED.value))["Sample interval"] == "done"
