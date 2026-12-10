# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Naming a device from whichever id an event happens to carry.

A Command's per-target events carry the node id its target set was built
from; property-level events carry the MAC. A reader shown either one has been
handed an identifier, not a device, so both must resolve to the same name.
"""

from __future__ import annotations

import pytest

from src.core.devices.node_queries import resolve_device_identity
from src.core.devices.records import NodeConfig
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit


def _store(*configs: NodeConfig) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for config in configs:
        store.put(NodeConfig, config.node_id, config)
    return store


_B07 = NodeConfig(node_id="N-7", device_id="00:00:5E:EF:10:00:00:0C", name="B-07")


def test_a_node_id_resolves() -> None:
    assert resolve_device_identity(_store(_B07), "N-7") == ("N-7", "B-07")


def test_a_mac_resolves_to_the_same_device() -> None:
    assert resolve_device_identity(_store(_B07), "00:00:5E:EF:10:00:00:0C") == ("N-7", "B-07")


def test_a_fleet_event_names_no_device() -> None:
    assert resolve_device_identity(_store(_B07), "fleet") == (None, None)


def test_an_uncommissioned_device_names_nothing() -> None:
    """The caller keeps the id it holds; inventing a name would be worse."""
    assert resolve_device_identity(_store(), "AA:BB") == (None, None)


def test_a_blank_name_is_no_name() -> None:
    unnamed = NodeConfig(node_id="N-9", device_id="AA:09", name="")
    assert resolve_device_identity(_store(unnamed), "N-9") == ("N-9", None)


def test_no_store_names_nothing() -> None:
    assert resolve_device_identity(None, "N-7") == (None, None)
