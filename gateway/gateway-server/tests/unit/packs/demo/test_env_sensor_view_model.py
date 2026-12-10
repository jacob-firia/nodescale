# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor as the demo pack's device kind: classification and its view model.

With the demo pack composed, a node reporting ``envsns`` (the demo
temp/humidity board) is the ``env_sensor`` kind, and its view model carries
what the sensor screen shows: the live readings, the thresholds, which alarm
conditions are active, and, for a Thread node, its uplink from the node's own
``thrdnet`` report. A product that does not compose the pack serves the node
as the generic variant, never a kind its API cannot describe.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from src.composition.demo import packs as demo_packs
from src.composition.pack_registries import reset_to
from src.core.devices.node_domain import Node
from src.core.devices.rules.build_node_view_model import build_node_view_model
from src.core.devices.rules.device_classification import (
    classification_kind_discriminators,
    role_for_kind,
)
from src.core.devices.rules.node_view_model_types import GenericNodeViewModel
from src.mesh.features_desc import NODE_SET
from src.packs.demo.view_model_types import EnvSensorNodeViewModel

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def demo_composed() -> Iterator[None]:
    """The registries as the reference application composes them, returned to the core's after."""
    reset_to(demo_packs())
    yield
    reset_to([])

_NOW = datetime(2026, 9, 22, 12, 0, tzinfo=UTC)
_SEEN = datetime(2026, 9, 22, 11, 59, 55, tzinfo=UTC).timestamp()

ENVSNS = {
    "air_temp": 23.4,
    "humidity": 88.0,
    "sensor_ok": True,
    "temp_high": 60.0,
    "temp_low": -20.0,
    "hum_high": 85.0,
    "hum_low": 15.0,
    "alarm_hyst": 2.0,
    "alarms_active": 1 << 2,  # HUM_HIGH
    "alarms_rtn": 0,
}
THRDNET = {
    "rloc16": 0x3C01,
    "extAddr": 0xBE4EDA99E6174317,
    "role": 2,
    "upRloc16": 0x3C00,
    "upExtAddr": 0xE257F89FFC7F2014,
    "pathCost": 1,
    "upRssi": -48,
    "upMargin": 52,
    "brRloc16": 0x3C00,
}


def env_node(*, thread: bool = True) -> Node:
    node = Node("18:B4:30:00:00:00:00:03")
    node.update_connectivity(status="online", poll_count=3, response_count=3, failed_polls=0, last_seen=_SEEN, uri=None)
    node.merge_feature_data(NODE_SET, {"uptime": 100, "meshRssi": -48})
    node.merge_feature_data("envsns", ENVSNS)
    if thread:
        node.merge_feature_data("thrdnet", THRDNET)
    return node


class TestClassification:
    def test_an_envsns_node_is_the_env_sensor_kind(self) -> None:
        assert env_node().device_type == "env_sensor"

    def test_the_kind_bridges_to_the_envsensor_role(self) -> None:
        assert role_for_kind("env_sensor") == "envsensor"
        assert "envsns" in dict(classification_kind_discriminators())["env_sensor"]

    def test_without_the_pack_the_node_is_of_no_kind(self) -> None:
        reset_to([])
        assert env_node().device_type is None
        assert isinstance(build_node_view_model(node=env_node(), now=_NOW), GenericNodeViewModel)


class TestEnvSensorViewModel:
    def test_the_sensor_screen_reads_everything_from_the_view_model(self) -> None:
        vm = build_node_view_model(node=env_node(), now=_NOW, node_id="WP-ENV", name="Cold room")
        assert isinstance(vm, EnvSensorNodeViewModel)
        assert vm.kind == "env_sensor"
        env = vm.env_sensor
        assert (env.air_temp, env.humidity, env.sensor_ok) == (23.4, 88.0, True)
        assert (env.temp_high, env.temp_low, env.hum_high, env.hum_low, env.alarm_hyst) == (
            60.0,
            -20.0,
            85.0,
            15.0,
            2.0,
        )
        active = [c.id for c in env.conditions if c.active]
        assert active == ["hum_high"]
        assert [c.label for c in env.conditions] == [
            "Temperature above temp_high threshold",
            "Temperature below temp_low threshold",
            "Humidity above hum_high threshold",
            "Humidity below hum_low threshold",
            "Sensor board not responding",
        ]

    def test_a_thread_node_carries_its_own_uplink_report(self) -> None:
        up = build_node_view_model(node=env_node(), now=_NOW).env_sensor.uplink
        assert up is not None
        assert (up.role, up.rloc16, up.parent_rloc16, up.border_router_rloc16) == (
            "child",
            "0x3c01",
            "0x3c00",
            "0x3c00",
        )
        assert (up.ext_addr, up.parent_ext_addr) == ("be4eda99e6174317", "e257f89ffc7f2014")
        assert (up.rssi_dbm, up.link_margin_db, up.path_cost) == (-48, 52, 1)

    def test_a_node_without_thrdnet_has_no_uplink(self) -> None:
        assert build_node_view_model(node=env_node(thread=False), now=_NOW).env_sensor.uplink is None

    def test_absent_readings_are_none_not_nan(self) -> None:
        node = env_node()
        node.merge_feature_data("envsns", {"air_temp": float("nan"), "humidity": float("nan"), "sensor_ok": False})
        env = build_node_view_model(node=node, now=_NOW).env_sensor
        assert (env.air_temp, env.humidity, env.sensor_ok) == (None, None, False)

    def test_sentinel_uplink_readings_are_absent(self) -> None:
        node = env_node()
        node.merge_feature_data(
            "thrdnet", {"upRloc16": 0xFFFE, "upExtAddr": 0, "pathCost": 255, "upRssi": -255, "upMargin": 255}
        )
        up = build_node_view_model(node=node, now=_NOW).env_sensor.uplink
        assert up is not None
        assert (up.parent_rloc16, up.parent_ext_addr, up.path_cost, up.rssi_dbm, up.link_margin_db) == (
            None,
            None,
            None,
            None,
            None,
        )

    def test_a_product_that_does_not_serve_the_kind_gets_the_generic_variant(self) -> None:
        vm = build_node_view_model(
            node=env_node(), now=_NOW, served_kinds=frozenset({"water_meter"})
        )
        assert isinstance(vm, GenericNodeViewModel)
        assert vm.kind == "unknown"

    def test_the_variant_serializes_camel_case(self) -> None:
        dumped = build_node_view_model(node=env_node(), now=_NOW).model_dump(by_alias=True)
        assert dumped["kind"] == "env_sensor"
        assert dumped["envSensor"]["airTemp"] == 23.4
        assert dumped["envSensor"]["uplink"]["linkMarginDb"] == 52
