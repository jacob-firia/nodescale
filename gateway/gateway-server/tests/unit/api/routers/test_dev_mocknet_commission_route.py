# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mock network's commission route finds a node's record by its device id, whatever the record's id."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from src.api.routers.dev_mocknet_routes import MockNetCommissionRequest, mocknet_commission
from src.core.devices.records import NodeConfig
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

_LEGACY_ID = "WP-AUTO-AA:BB:CC:DD:EE:01"
_DEVICE_ID = "AA:BB:CC:DD:EE:01"


def _store(*configs: NodeConfig) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    for config in configs:
        store.put(NodeConfig, config.node_id, config)
    return store


@pytest.mark.parametrize("node_id", [_LEGACY_ID, f"node-{_DEVICE_ID}"])
async def test_the_route_writes_to_the_record_holding_the_device(node_id: str) -> None:
    store = _store(
        NodeConfig(node_id=node_id, device_id=_DEVICE_ID, name="N-1"),
        NodeConfig(node_id="node-AA:BB:CC:DD:EE:02", device_id="AA:BB:CC:DD:EE:02", name="N-2"),
    )
    mesh_service = MagicMock()

    with patch("src.api.routers.dev_mocknet_routes.set_device_properties") as write:
        await mocknet_commission(_DEVICE_ID, MockNetCommissionRequest(lat=40.0, lng=-40.0), store, mesh_service)

    write.assert_called_once()
    args: tuple[Any, ...] = write.call_args.args
    assert args[2] == node_id


async def test_a_device_with_no_record_is_404() -> None:
    with pytest.raises(HTTPException) as caught:
        await mocknet_commission(_DEVICE_ID, MockNetCommissionRequest(lat=40.0, lng=-40.0), _store(), MagicMock())
    assert caught.value.status_code == 404
