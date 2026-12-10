# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A secure mock node refuses over the mesh what a secure firmware build refuses.

The table is shared/mesh_commands.py, the same one the firmware's filter is
generated from, so these cases run over every row of it: a secure node answers
the mesh-read lines and refuses the rest with the firmware's reply, a dev node
answers everything.
"""

from __future__ import annotations

import pytest

from src.mesh import mesh_commands
from src.simulation.mock.core import secure_node
from src.simulation.mock.scenarios.factory import NodeFactory
from src.simulation.mock.scenarios.loader import ScenarioLoader

pytestmark = pytest.mark.unit

REFUSAL = "refused: USB only in a secure build"


def _line(pattern: str) -> str:
    """A command line the pattern matches: each `*` stands for one word."""
    return " ".join("x" if w == "*" else w for w in pattern.split())


def _node(*, secure: bool):
    NodeFactory.compose(packs=[])
    node = NodeFactory.create_node("tst_node-1", "firmware_update", {})
    if secure:
        secure_node.make_secure(node)
    return node


def test_the_refusal_is_the_firmwares() -> None:
    assert secure_node.REFUSAL == mesh_commands.REFUSAL == REFUSAL


@pytest.mark.parametrize(
    ("pattern", "klass"),
    [(p, c) for p, c, _ in mesh_commands.COMMANDS],
    ids=[p for p, _, _ in mesh_commands.COMMANDS],
)
async def test_a_secure_node_answers_mesh_read_lines_and_refuses_the_rest(pattern: str, klass: str) -> None:
    node = _node(secure=True)
    reply = await node.handle_cmd(None, [_line(pattern)])
    if klass == mesh_commands.MESH_READ:
        assert reply != REFUSAL
    else:
        assert reply == REFUSAL


@pytest.mark.parametrize("pattern", [p for p, _, _ in mesh_commands.COMMANDS])
async def test_a_dev_node_answers_every_line(pattern: str) -> None:
    node = _node(secure=False)
    assert await node.handle_cmd(None, [_line(pattern)]) != REFUSAL


@pytest.mark.parametrize("line", ["py print(1)", "version extra", "", "an_app_command"])
async def test_a_secure_node_refuses_lines_the_table_does_not_list(line: str) -> None:
    node = _node(secure=True)
    assert await node.handle_cmd(None, [line]) == REFUSAL


async def test_a_secure_node_keeps_its_name_when_the_mesh_renames_it_but_reads_it() -> None:
    node = _node(secure=True)
    before = node.network_name
    assert await node.handle_cmd(None, ["wisun name Lab-Net-9"]) == REFUSAL
    assert node.network_name == before
    assert await node.handle_cmd(None, ["wisun name"]) == f"Network Name: {before}\r\n"


async def test_a_dev_node_takes_a_new_name_over_the_mesh() -> None:
    node = _node(secure=False)
    reply = await node.handle_cmd(None, ["wisun name Lab-Net-9"])
    assert reply.startswith('Network name set to "Lab-Net-9"')
    assert node.network_name == "Lab-Net-9"


def test_the_secure_demo_scenario_builds_two_secure_nodes_beside_dev_ones() -> None:
    config = ScenarioLoader().load_scenario("secure_demo")
    NodeFactory.compose(packs=[])
    secure = {}
    for node_config in config.nodes:
        for node in NodeFactory.create_nodes_from_config(node_config):
            secure[node.device_id] = secure_node.is_secure(node)
    assert secure == {
        "tst_node-1": False,
        "tst_node-2": True,
        "tst_node-3": False,
        "tst_node-4": True,
        "tst_node-5": False,
    }


def test_a_scenario_gives_a_secure_node_its_site_key() -> None:
    from src.simulation.mock.scenarios.schema import ScenarioNodeConfig

    point = "ab" * 64
    NodeFactory.compose(packs=[])
    config = ScenarioNodeConfig(template="firmware_update", count=1, secure=True, site_key=point)
    (node,) = NodeFactory.create_nodes_from_config(config)
    assert secure_node.is_secure(node)
    assert node.site_key == bytes.fromhex(point)


def test_a_site_key_must_be_128_hex_digits() -> None:
    from pydantic import ValidationError

    from src.simulation.mock.scenarios.schema import ScenarioNodeConfig

    with pytest.raises(ValidationError):
        ScenarioNodeConfig(template="firmware_update", count=1, secure=True, site_key="ab" * 32)
