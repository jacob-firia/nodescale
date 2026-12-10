# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Both property write doors and the fleet gate apply the installed write policies.

The policy here is a probe on the core's own ``node`` set, so the doors are
tested without any pack: writing ``lat`` carries ``lon``, ``elevation`` is
refused fleet-wide, and ``elevation`` 7 is sent only to nodes that report the ``app`` set.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.records import NodeConfig
from src.core.devices.rules.write_policies import WRITE_POLICIES, WritePolicy
from src.core.devices.use_cases.bulk_job_orchestrator import fleet_write_refusal
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties, set_single_property
from src.infrastructure.store.store import Store
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

_PROBE = WritePolicy(
    riders={"lat": {"lon": 0}},
    fleet_refusals={"elevation": "probe reason"},
    requires_app_set={"elevation": {7: "needs the app set"}},
)


@pytest.fixture(autouse=True)
def probe_policy() -> Iterator[None]:
    WRITE_POLICIES.install([(NODE_SET, _PROBE)])
    yield
    WRITE_POLICIES.reset()


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(NodeConfig, "node-1", NodeConfig(node_id="node-1", device_id="AA:BB", name="probe"))
    return store


def _mesh() -> Any:
    mesh = MagicMock()
    node = MagicMock()
    node.status = ConnectionStatus.ONLINE
    mesh.get_node.return_value = node
    mesh.node_learned_sets.return_value = {}
    mesh.node_learned_hints.return_value = {}
    mesh.set_desired_property.return_value = {"desired": 1, "syncStatus": "pending"}
    return mesh


def _written(mesh: Any) -> dict[tuple[str, str], Any]:
    return {(c.args[1], c.args[2]): c.args[3] for c in mesh.set_desired_property.call_args_list}


def test_the_batch_door_adds_the_rider() -> None:
    mesh = _mesh()

    result = set_device_properties(_store(), mesh, "node-1", {NODE_SET: {"lat": 12}})

    assert _written(mesh) == {(NODE_SET, "lat"): 12, (NODE_SET, "lon"): 0}
    assert result.applied_properties == {NODE_SET: {"lat": 12, "lon": 0}}


def test_the_batch_door_keeps_a_rider_the_caller_names() -> None:
    mesh = _mesh()

    set_device_properties(_store(), mesh, "node-1", {NODE_SET: {"lat": 12, "lon": 34}})

    assert _written(mesh) == {(NODE_SET, "lat"): 12, (NODE_SET, "lon"): 34}


def test_the_single_property_door_adds_the_rider() -> None:
    mesh = _mesh()

    set_single_property(_store(), mesh, "node-1", NODE_SET, "lat", 12)

    assert _written(mesh) == {(NODE_SET, "lat"): 12, (NODE_SET, "lon"): 0}


def test_with_no_policy_a_write_is_only_itself() -> None:
    WRITE_POLICIES.reset()
    mesh = _mesh()

    set_single_property(_store(), mesh, "node-1", NODE_SET, "lat", 12)

    assert _written(mesh) == {(NODE_SET, "lat"): 12}


def test_the_fleet_gate_gives_the_pack_s_reason() -> None:
    assert fleet_write_refusal(NODE_SET, "elevation") == "node.elevation: probe reason"
    assert fleet_write_refusal(NODE_SET, "lat") is None


def _mesh_without_app_set() -> Any:
    """An online node that reports no app feature set."""
    mesh = _mesh()
    mesh.get_reported_property.return_value = None
    return mesh


def test_the_batch_door_refuses_a_node_without_the_app_set_the_listed_value_and_sends_the_rest() -> None:
    mesh = _mesh_without_app_set()

    result = set_device_properties(_store(), mesh, "node-1", {NODE_SET: {"elevation": 7, "lon": 3}})

    assert result.status == "partial"
    assert result.failed_properties == {NODE_SET: ["elevation: needs the app set"]}
    assert _written(mesh) == {(NODE_SET, "lon"): 3}


def test_the_single_property_door_refuses_a_node_without_the_app_set_the_listed_value() -> None:
    mesh = _mesh_without_app_set()

    result = set_single_property(_store(), mesh, "node-1", NODE_SET, "elevation", 7)

    assert result.status == "failed"
    assert result.failed_properties == {"_node": ["node.elevation: needs the app set"]}
    mesh.set_desired_property.assert_not_called()


def test_a_node_with_the_app_set_is_sent_the_listed_value() -> None:
    mesh = _mesh()
    mesh.get_reported_property.return_value = ""

    set_single_property(_store(), mesh, "node-1", NODE_SET, "elevation", 7)

    assert _written(mesh) == {(NODE_SET, "elevation"): 7}
