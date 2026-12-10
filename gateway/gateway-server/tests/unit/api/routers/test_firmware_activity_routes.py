# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit test for the external-firmware-activity route handler."""

from typing import Any

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.records import NodeConfig
from src.mesh.features_desc import NODE_SET


class _StubStore:
    def __init__(self, configs: list[NodeConfig]) -> None:
        self._configs = configs

    def get_all(self, record_type: Any) -> list[Any]:
        return list(self._configs) if record_type is NodeConfig else []


class _StubCoordinator:
    def get_active_node_ids(self) -> set[str]:
        return set()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_route_returns_enveloped_activity(monkeypatch: pytest.MonkeyPatch) -> None:
    # request_id is read from a contextvar inside envelope(); seed it.
    from src.infrastructure.server import request_context

    monkeypatch.setattr(request_context, "get_request_id", lambda: "test-req")

    from src.api.routers.firmware_activity_routes import get_external_firmware_activity

    registry = NodeRegistry()
    node = registry.get_or_create("MAC-1")
    node.merge_feature_data(NODE_SET, {"fwMainCur": 1.4, "fwMainSet": 1.5, "fwMainPct": 55})
    store = _StubStore([NodeConfig(node_id="wp1", device_id="MAC-1", name="Row 1")])

    result = await get_external_firmware_activity(
        node_registry=registry,
        store=store,
        coordinator=_StubCoordinator(),
    )

    assert result.data.total == 1
    assert result.data.items[0].node_id == "wp1"
    assert result.meta.request_id == "test-req"
