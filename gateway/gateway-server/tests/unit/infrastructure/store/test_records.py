# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for store record types."""

import pytest

from src.core.devices.records import NodeConfig

pytestmark = pytest.mark.unit


class TestNodeConfig:
    def test_frozen(self) -> None:
        wc = NodeConfig(node_id="node-1", device_id="aa:bb:cc", name="Row A")
        with pytest.raises(AttributeError):
            wc.name = "changed"  # type: ignore[misc]

    def test_defaults(self) -> None:
        wc = NodeConfig(node_id="node-1", device_id="aa:bb:cc", name="Row A")
        assert wc.is_detached is False
        assert wc.nv_config == {}
        assert not hasattr(wc, "device_type")

    def test_full_construction(self) -> None:
        wc = NodeConfig(
            node_id="node-1",
            device_id="aa:bb:cc",
            name="Row A",
            commissioned_at=1710000000.0,
            nv_config={"envsns": {"temp_high": 30.0}},
        )
        assert wc.nv_config["envsns"]["temp_high"] == 30.0
