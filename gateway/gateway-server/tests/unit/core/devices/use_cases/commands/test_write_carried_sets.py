# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A write to a set the node does not carry is refused by name, never sent.

An image may leave out an optional set (tagctl, thrdnet). The node would skip
a write to it without a word, and the gateway would wait for an echo that
never comes, so both write doors refuse such a write against the node's own
declaration (``featSets``) and send the rest.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.records import NodeConfig
from src.core.devices.use_cases.commands.set_device_properties import set_device_properties, set_single_property
from src.infrastructure.store.store import Store
from src.mesh import ConnectionStatus
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

NOT_CARRIED = "Not delivered — the device does not carry the tagctl feature set"


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    store.put(NodeConfig, "node-1", NodeConfig(node_id="node-1", device_id="AA:BB", name="probe"))
    return store


def _mesh(reported: dict[tuple[str, str], Any]) -> Any:
    mesh = MagicMock()
    node = MagicMock()
    node.status = ConnectionStatus.ONLINE
    mesh.get_node.return_value = node
    mesh.node_learned_sets.return_value = {}
    mesh.node_learned_hints.return_value = {}
    mesh.get_reported_property.side_effect = lambda _device, fs, prop: reported.get((fs, prop))
    mesh.set_desired_property.return_value = {"desired": 1, "syncStatus": "pending"}
    return mesh


def _written(mesh: Any) -> dict[tuple[str, str], Any]:
    return {(c.args[1], c.args[2]): c.args[3] for c in mesh.set_desired_property.call_args_list}


# node (1) and pwr (6): a node whose image leaves tagctl (9) out.
WITHOUT_TAGCTL = {(NODE_SET, "featSets"): [1, 6]}
WITH_TAGCTL = {(NODE_SET, "featSets"): [1, 6, 9]}


def test_the_batch_door_refuses_the_set_and_sends_the_rest() -> None:
    mesh = _mesh(WITHOUT_TAGCTL)

    result = set_device_properties(_store(), mesh, "node-1", {"tagctl": {"scan_en": True}, NODE_SET: {"lat": 12}})

    assert result.status == "partial"
    assert result.failed_properties == {"tagctl": [f"scan_en: {NOT_CARRIED}"]}
    assert _written(mesh) == {(NODE_SET, "lat"): 12}


def test_the_batch_door_fails_a_batch_of_only_that_set() -> None:
    mesh = _mesh(WITHOUT_TAGCTL)

    result = set_device_properties(_store(), mesh, "node-1", {"tagctl": {"scan_en": True}})

    assert result.status == "failed"
    assert result.failed_properties == {"tagctl": [f"scan_en: {NOT_CARRIED}"]}
    assert _written(mesh) == {}


def test_the_single_property_door_refuses_it() -> None:
    mesh = _mesh(WITHOUT_TAGCTL)

    result = set_single_property(_store(), mesh, "node-1", "tagctl", "scan_en", True)

    assert result.status == "failed"
    assert result.failed_properties == {"_node": [f"tagctl.scan_en: {NOT_CARRIED}"]}
    assert _written(mesh) == {}


def test_a_node_that_carries_the_set_takes_the_write() -> None:
    mesh = _mesh(WITH_TAGCTL)

    set_device_properties(_store(), mesh, "node-1", {"tagctl": {"scan_en": True}})

    assert _written(mesh) == {("tagctl", "scan_en"): True}


def test_a_feature_mask_declares_nothing() -> None:
    mesh = _mesh({(NODE_SET, "featureMask"): (1 << 0) | (1 << 5)})

    set_device_properties(_store(), mesh, "node-1", {"tagctl": {"scan_en": True}})

    assert _written(mesh) == {("tagctl", "scan_en"): True}


def test_a_node_that_has_declared_nothing_gets_the_write() -> None:
    mesh = _mesh({})

    set_device_properties(_store(), mesh, "node-1", {"tagctl": {"scan_en": True}})

    assert _written(mesh) == {("tagctl", "scan_en"): True}
