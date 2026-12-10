# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one place a border-router adapter is chosen and built.

Resolution order, as the gateway applies it at startup:

1. an explicit ``BORDER_ROUTER`` setting wins;
2. otherwise, anything that has always meant "mock mesh" (the dev-endpoints
   flag, a patched-in mock transport) still means mock, so every dev entry
   point and test harness keeps its mock mesh without naming it;
3. otherwise, the product's declared default.
"""

from __future__ import annotations

import pytest

from src.mesh.border_router.factory import (
    OpenThreadOptions,
    create_border_router_adapter,
    resolve_border_router_kind,
)
from src.mesh.border_router.mock import MockBorderRouterAdapter
from src.mesh.border_router.openthread import OpenThreadBorderRouterAdapter
from src.mesh.border_router.wsbrd import WsbrdBorderRouterAdapter

pytestmark = pytest.mark.unit


class TestResolve:
    @pytest.mark.parametrize("configured", ["wsbrd", "openthread", "mock"])
    @pytest.mark.parametrize("mock_implied", [False, True])
    @pytest.mark.parametrize("product_default", ["wsbrd", "mock"])
    def test_an_explicit_setting_wins(self, configured: str, mock_implied: bool, product_default: str) -> None:
        kind = resolve_border_router_kind(
            configured=configured,  # type: ignore[arg-type]
            product_default=product_default,  # type: ignore[arg-type]
            mock_mesh_implied=mock_implied,
        )
        assert kind == configured

    @pytest.mark.parametrize("product_default", ["wsbrd", "mock"])
    def test_a_mock_mesh_implied_by_dev_flags_stays_mock(self, product_default: str) -> None:
        kind = resolve_border_router_kind(
            configured=None,
            product_default=product_default,  # type: ignore[arg-type]
            mock_mesh_implied=True,
        )
        assert kind == "mock"

    @pytest.mark.parametrize("product_default", ["wsbrd", "openthread", "mock"])
    def test_otherwise_the_product_default(self, product_default: str) -> None:
        kind = resolve_border_router_kind(
            configured=None,
            product_default=product_default,  # type: ignore[arg-type]
            mock_mesh_implied=False,
        )
        assert kind == product_default

    def test_an_unknown_value_is_refused_by_name(self) -> None:
        with pytest.raises(ValueError, match="otbr"):
            resolve_border_router_kind(
                configured="otbr",  # type: ignore[arg-type]
                product_default="wsbrd",
                mock_mesh_implied=False,
            )


class TestCreate:
    def test_wsbrd(self) -> None:
        assert type(create_border_router_adapter("wsbrd")) is WsbrdBorderRouterAdapter

    async def test_mock_follows_the_registry_it_is_given(self) -> None:
        adapter = create_border_router_adapter("mock", registered_node_ids=lambda: ["wp_000"])
        assert type(adapter) is MockBorderRouterAdapter
        assert [e.node_ipv6 for e in await adapter.topology_client.get_routing_graph()] == ["wp_000"]

    def test_openthread_defaults_to_its_deployment(self) -> None:
        adapter = create_border_router_adapter("openthread")
        assert type(adapter) is OpenThreadBorderRouterAdapter
        assert adapter._ctl.socket_path == "/run/openthread/openthread-wpan0.sock"  # type: ignore[attr-defined]
        assert adapter._container_name == "openthread"  # type: ignore[attr-defined]

    def test_openthread_is_built_where_the_options_say(self) -> None:
        options = OpenThreadOptions(
            ctl_socket="/run/ot/ctl.sock", container_name="ot", rcp_reset_command=("reset", "-n")
        )
        adapter = create_border_router_adapter("openthread", openthread=options)
        assert adapter._ctl.socket_path == "/run/ot/ctl.sock"  # type: ignore[attr-defined]
        assert adapter._container_name == "ot"  # type: ignore[attr-defined]
        assert adapter._rcp_reset_command == ("reset", "-n")  # type: ignore[attr-defined]

    async def test_openthread_merges_the_reports_it_is_given(self) -> None:
        calls: list[int] = []

        def reports() -> list:
            calls.append(1)
            return []

        adapter = create_border_router_adapter("openthread", node_uplink_reports=reports)
        assert adapter._mesh._node_reports is reports  # type: ignore[attr-defined]

    def test_an_unknown_kind_is_refused_by_name(self) -> None:
        with pytest.raises(ValueError, match="zigbee"):
            create_border_router_adapter("zigbee")  # type: ignore[arg-type]
