# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a node kind shares with the rest of the fleet: ``MockNode.join_network`` and ``MockNetwork.shared``."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.network import MockNetwork
from src.simulation.mock.scenarios.factory import NodeFactory
from src.simulation.mock.scenarios.schema import ScenarioConfig

pytestmark = pytest.mark.unit


class _Ledger:
    """A fleet-wide object; counts how many were built."""

    built = 0

    def __init__(self) -> None:
        type(self).built += 1


class _SharingNode(MockNode):
    def join_network(self, network: MockNetwork) -> None:
        self.ledger = network.shared("ledger", _Ledger)


def test_one_key_builds_one_object() -> None:
    net = MockNetwork()
    _Ledger.built = 0

    first = net.shared("ledger", _Ledger)

    assert net.shared("ledger", _Ledger) is first
    assert _Ledger.built == 1


def test_another_network_builds_its_own() -> None:
    assert MockNetwork().shared("ledger", _Ledger) is not MockNetwork().shared("ledger", _Ledger)


@pytest.fixture
def _sharing_template() -> Any:
    NodeFactory.compose(
        packs=[SimpleNamespace(id="probe", mock_templates={"sharing": _SharingNode}, mock_scenarios=None)]
    )
    yield
    NodeFactory.compose(packs=[])


@pytest.mark.usefixtures("_sharing_template")
async def test_every_node_a_scenario_builds_joins_the_network() -> None:
    from src.mesh.transport_factory import clear_transport_overrides, set_transport_overrides
    from src.simulation.mock.mesh_bus import MockCoAPRPC, MockUDP6RPC

    net = MockNetwork()
    scenario = ScenarioConfig.model_validate(
        {
            "name": "t",
            "nodes": [
                {"template": "sharing", "count": 2, "id_pattern": "share-{i}"},
                {"template": "envsensor", "count": 1, "id_pattern": "env-{i}"},
            ],
        }
    )
    set_transport_overrides(coap=MockCoAPRPC, udp6=MockUDP6RPC)
    try:
        await net._create_nodes_from_scenario(scenario)
        sharing = [node for node in net.registry.get_all() if isinstance(node, _SharingNode)]
        assert len(sharing) == 2
        assert sharing[0].ledger is sharing[1].ledger
        assert len(net.registry.get_all()) == 3
    finally:
        for rpc in [*net._coap_rpcs, *net._udp_rpcs]:
            await rpc.shutdown()
        net.registry.clear()
        clear_transport_overrides()
