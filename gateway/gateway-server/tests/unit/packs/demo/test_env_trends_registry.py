# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The environmental sensor's temperature and humidity trend series, and how the demo pack wires them."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, cast

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.shared.clock import TestClock, reset_clock, set_clock
from src.mesh.features_desc import NODE_SET
from src.packs.demo.env_trends_handler import make_env_trends_handler
from src.packs.demo.env_trends_registry import EnvTrendsRegistry
from src.packs.demo.services import ENV_TRENDS_REGISTRY, build_demo_services

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

# The samples sit in the four hours before NOW. The hourly window is laid out
# back from the core clock when a device's first reading creates it, so the
# clock is pinned to NOW: a T0 read from the wall clock at import put the last
# sample one hour short of the window's newest bucket whenever an hour turned
# between import and the test.
T0 = datetime(2026, 1, 1, 8, tzinfo=UTC)
NOW = T0 + timedelta(hours=4, minutes=30)


@pytest.fixture(autouse=True)
def _pin_the_window_clock() -> Iterator[None]:
    pinned = TestClock()
    pinned.set_time(NOW)
    set_clock(pinned)
    try:
        yield
    finally:
        reset_clock()


class TestRegistry:
    def test_samples_are_kept_in_order_with_their_time(self) -> None:
        reg = EnvTrendsRegistry()
        reg.record("dev", 21.0, 40.0, T0)
        reg.record("dev", 22.0, None, T0 + timedelta(seconds=5))
        assert reg.samples("dev") == [(T0, 21.0, 40.0), (T0 + timedelta(seconds=5), 22.0, None)]

    def test_hourly_averages_per_series(self) -> None:
        reg = EnvTrendsRegistry()
        reg.record("dev", 20.0, 40.0, T0)
        reg.record("dev", 22.0, 50.0, T0 + timedelta(minutes=10))
        reg.record("dev", 30.0, None, T0 + timedelta(hours=1))
        temperature, humidity = reg.hourly("dev", hours=12)
        assert temperature == [21.0, 30.0]
        assert humidity == [45.0]

    def test_the_period_keeps_only_the_latest_hours(self) -> None:
        reg = EnvTrendsRegistry()
        for h in range(5):
            reg.record("dev", float(h), float(h), T0 + timedelta(hours=h))
        assert reg.hourly("dev", hours=2) == ([3.0, 4.0], [3.0, 4.0])

    def test_a_sample_with_no_reading_is_not_kept(self) -> None:
        reg = EnvTrendsRegistry()
        reg.record("dev", None, None, T0)
        assert reg.samples("dev") == []
        assert reg.hourly("dev", hours=1) == ([], [])

    def test_samples_are_bounded(self) -> None:
        reg = EnvTrendsRegistry(max_samples=3)
        for i in range(5):
            reg.record("dev", float(i), None, T0 + timedelta(seconds=i))
        assert [s[1] for s in reg.samples("dev")] == [2.0, 3.0, 4.0]

    def test_an_unknown_device_has_no_trend(self) -> None:
        reg = EnvTrendsRegistry()
        assert reg.samples("nope") == []
        assert reg.hourly("nope", hours=12) == ([], [])

    def test_remove_drops_a_device(self) -> None:
        reg = EnvTrendsRegistry()
        reg.record("dev", 21.0, 40.0, T0)
        reg.remove("dev")
        assert reg.samples("dev") == []


def _poll(device_id: str, raw: dict | None, responses: int = 1) -> PollResult:
    # As the gateway builds it: a poll that brought nothing new is not a
    # "success", though the node answered and its response count moved.
    return PollResult(
        device_id=device_id,
        success=bool(raw),
        raw_data=raw,
        reason=None if raw else "no_data",
        connectivity=ConnectivityInfo(
            status="online", poll_count=responses, response_count=responses, failed_polls=0, last_seen=1000.0, uri=None
        ),
    )


class TestHandler:
    def test_a_poll_of_an_env_sensor_records_its_readings(self) -> None:
        nodes = NodeRegistry()
        node = nodes.get_or_create("dev")
        node.merge_feature_data("envsns", {"air_temp": 21.5, "humidity": 45.0})
        reg = EnvTrendsRegistry()
        make_env_trends_handler(reg, nodes)(None, _poll("dev", {"envsns": {}}))  # type: ignore[arg-type]
        ((_, temp, hum),) = reg.samples("dev")
        assert (temp, hum) == (21.5, 45.0)

    def test_a_poll_with_nothing_new_still_records_the_readings(self) -> None:
        # A steady sensor's readings stay inside their deadband, so its polls
        # carry no envsns change; the trend still needs a point per poll.
        nodes = NodeRegistry()
        nodes.get_or_create("dev").merge_feature_data("envsns", {"air_temp": 21.5, "humidity": 45.0})
        reg = EnvTrendsRegistry()
        handler = make_env_trends_handler(reg, nodes)
        handler(None, _poll("dev", {"envsns": {"air_temp": 21.5}}, responses=1))  # type: ignore[arg-type]
        handler(None, _poll("dev", {}, responses=2))  # type: ignore[arg-type]
        assert [(t, h) for _, t, h in reg.samples("dev")] == [(21.5, 45.0), (21.5, 45.0)]

    def test_a_missed_poll_records_nothing(self) -> None:
        # A miss reaches the handlers too, with the node's response count unmoved.
        nodes = NodeRegistry()
        nodes.get_or_create("dev").merge_feature_data("envsns", {"air_temp": 21.5, "humidity": 45.0})
        reg = EnvTrendsRegistry()
        handler = make_env_trends_handler(reg, nodes)
        handler(None, _poll("dev", {"envsns": {"air_temp": 21.5}}, responses=1))  # type: ignore[arg-type]
        handler(None, _poll("dev", None, responses=1))  # type: ignore[arg-type]
        assert len(reg.samples("dev")) == 1

    def test_nan_readings_are_absent(self) -> None:
        nodes = NodeRegistry()
        nodes.get_or_create("dev").merge_feature_data("envsns", {"air_temp": float("nan"), "humidity": 45.0})
        reg = EnvTrendsRegistry()
        make_env_trends_handler(reg, nodes)(None, _poll("dev", {"envsns": {}}))  # type: ignore[arg-type]
        ((_, temp, hum),) = reg.samples("dev")
        assert (temp, hum) == (None, 45.0)

    @pytest.mark.parametrize("raw", [None, {NODE_SET: {}}])
    def test_nothing_is_recorded_without_a_reading(self, raw: dict | None) -> None:
        nodes = NodeRegistry()
        nodes.get_or_create("dev").merge_feature_data(NODE_SET, {"uptime": 1})
        reg = EnvTrendsRegistry()
        make_env_trends_handler(reg, nodes)(None, _poll("dev", raw))  # type: ignore[arg-type]
        assert reg.samples("dev") == []


class TestPackServices:
    """The pack's lifespan services: one registry, filled by its handler, published by name, cleared on delete."""

    def test_the_handler_fills_the_published_registry_and_a_delete_clears_it(self) -> None:
        services = build_demo_services(cast("Any", None))
        registry = services.provided[ENV_TRENDS_REGISTRY]
        nodes = NodeRegistry()
        nodes.get_or_create("dev").merge_feature_data("envsns", {"air_temp": 21.5, "humidity": 45.0})

        (make,) = services.ingestion_handlers
        make(node_registry=nodes)(None, _poll("dev", {"envsns": {}}))
        assert len(registry.samples("dev")) == 1

        # The core calls each hook with the node id and the MAC; the series are keyed by MAC.
        for hook in services.on_device_removed:
            hook("N-1", "dev")
        assert registry.samples("dev") == []
