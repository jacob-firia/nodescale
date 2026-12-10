# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``MeshService.get_reported_property`` reads the twin a device has built up."""

from __future__ import annotations

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.mesh.features_desc import NODE_SET
from src.mesh.service import MeshService

pytestmark = pytest.mark.unit


def _service() -> MeshService:
    return MeshService.__new__(MeshService)


def test_without_a_registry_nothing_is_known() -> None:
    service = _service()
    service._node_registry = None

    assert service.get_reported_property("AA:BB", NODE_SET, "fwMainCur") is None


def test_it_reads_what_the_device_reported() -> None:
    registry = NodeRegistry()
    registry.get_or_create("AA:BB").merge_feature_data(NODE_SET, {"fwMainCur": 6.5})
    service = _service()
    service._gateway = None
    service._pending_node_registry = None
    service.set_node_registry(registry)

    assert service.get_reported_property("AA:BB", NODE_SET, "fwMainCur") == 6.5
    assert service.get_reported_property("AA:BB", NODE_SET, "fwCoprocCur") is None
    assert service.get_reported_property("AA:BB", "envsns", "temp_high") is None
    assert service.get_reported_property("CC:DD", NODE_SET, "fwMainCur") is None
