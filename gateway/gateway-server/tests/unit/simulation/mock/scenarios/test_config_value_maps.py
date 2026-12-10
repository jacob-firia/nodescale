# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node class's ``config_value_maps`` turn the names a scenario writes into the integers it takes."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, ClassVar

import pytest

from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.scenarios.factory import NodeFactory

pytestmark = pytest.mark.unit


class _LevelNode(MockNode):
    config_value_maps: ClassVar[dict[str, dict[str, int]]] = {"level": {"LOW": 1, "HIGH": 2}}

    def __init__(self, device_id: str, coap_rpc: Any = None, udp_rpc: Any = None, level: int = 0) -> None:
        super().__init__(device_id, coap_rpc, udp_rpc)
        self.level = level


@pytest.fixture(autouse=True)
def _compose_probe() -> Any:
    NodeFactory.compose(
        packs=[SimpleNamespace(id="probe", mock_templates={"level_probe": _LevelNode}, mock_scenarios=None)]
    )
    yield
    NodeFactory.compose(packs=[])


def _level(value: object) -> object:
    return NodeFactory.create_node("probe-1", "level_probe", {"level": value}).level


def test_a_name_becomes_its_integer_whatever_its_case() -> None:
    assert _level("high") == 2


def test_an_integer_passes_through() -> None:
    assert _level(1) == 1


def test_an_unknown_name_is_passed_on_unconverted() -> None:
    assert _level("medium") == "medium"


def test_a_class_without_maps_takes_the_config_as_written() -> None:
    node = NodeFactory.create_node("env-1", "envsensor", {"air_temp": 30.0})

    assert node._air_temp == 30.0
