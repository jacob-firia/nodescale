# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's mock-node command verbs, composed beside the core's."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.simulation.mock import network
from src.simulation.mock.network import _COMMAND_HANDLERS
from src.simulation.mock.scenarios.factory import NodeFactory


def _ping(node: Any, args: dict[str, Any], net: Any) -> dict[str, Any]:
    return {"success": True, "pong": args.get("n")}


@pytest.fixture
def restore_verbs():
    yield
    NodeFactory.compose(packs=[])


@pytest.mark.unit
@pytest.mark.usefixtures("restore_verbs")
class TestPackMockVerbs:
    def test_a_pack_verb_is_dispatched(self) -> None:
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=None, mock_verbs={"ping": _ping})])
        assert _COMMAND_HANDLERS["ping"] is _ping
        assert "set_online" in _COMMAND_HANDLERS

    def test_the_next_product_does_not_keep_it(self) -> None:
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=None, mock_verbs={"ping": _ping})])
        NodeFactory.compose(packs=[])
        assert "ping" not in _COMMAND_HANDLERS

    def test_a_core_verb_may_be_declared_only_with_its_handler(self) -> None:
        same = {"set_online": network._cmd_set_online}
        NodeFactory.compose(packs=[SimpleNamespace(mock_templates={}, mock_scenarios=None, mock_verbs=same)])
        with pytest.raises(ValueError, match="'set_online' is declared with a handler other"):
            NodeFactory.compose(
                packs=[SimpleNamespace(mock_templates={}, mock_scenarios=None, mock_verbs={"set_online": _ping})]
            )
