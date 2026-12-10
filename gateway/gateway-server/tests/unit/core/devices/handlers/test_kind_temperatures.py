# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The temperature handlers read a node's temperatures through its device kind.

A device kind names how its devices' temperatures are read from their reported
feature sets (``DeviceKind.temperatures``). The field summary and per-device
temperature trend handlers forward what the first kind with a reading gives,
and skip a node no kind reads a temperature from. These tests register a probe
kind of their own, whose devices report a list of readings in ``probeset``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.node_domain import NodeRegistry
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind, device_temperatures
from src.core.devices.use_cases.handlers.field_summary_handler import make_field_summary_handler
from src.core.devices.use_cases.handlers.temp_trends_handler import make_temp_trends_handler
from src.core.devices.use_cases.temp_trends_registry import TempTrendsRegistry
from src.mesh.features_desc import NODE_SET

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

pytestmark = pytest.mark.unit

DEVICE = "AA:BB:CC:DD:EE:30"


def _probe_temperatures(feature_data: Callable[[str], Mapping[str, Any] | None]) -> list[float | None]:
    data = feature_data("probeset")
    return list(data.get("levels") or []) if data is not None else []


PROBE = DeviceKind("probe", "probe", 10, temperatures=_probe_temperatures)


@pytest.fixture(autouse=True)
def probe_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, PROBE)})


def _registry(**feature_sets: dict[str, Any]) -> NodeRegistry:
    registry = NodeRegistry()
    node = registry.get_or_create(DEVICE)
    for name, data in feature_sets.items():
        node.merge_feature_data(name, data)
    return registry


def _poll(raw_data: dict[str, Any] | None) -> PollResult:
    return PollResult(
        device_id=DEVICE,
        success=raw_data is not None,
        raw_data=raw_data,
        reason=None if raw_data is not None else "timeout",
        connectivity=ConnectivityInfo(
            status="online" if raw_data is not None else "offline",
            poll_count=1,
            response_count=1 if raw_data is not None else 0,
            failed_polls=0,
            last_seen=1000.0,
            uri=None,
        ),
    )


def test_the_kinds_reading_is_the_nodes_temperatures() -> None:
    node = _registry(probeset={"levels": [21.5, None, 23.0]}).get(DEVICE)

    assert node is not None
    assert device_temperatures(node.get_feature_data) == [21.5, None, 23.0]


def test_a_node_no_kind_reads_has_no_temperatures() -> None:
    node = _registry(**{NODE_SET: {"uptime": 5}}).get(DEVICE)

    assert node is not None
    assert device_temperatures(node.get_feature_data) == []


def test_a_set_no_registered_kind_reads_gives_no_temperatures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in CORE_DEVICE_KINDS})
    node = _registry(probeset={"levels": [21.5]}).get(DEVICE)

    assert node is not None
    assert device_temperatures(node.get_feature_data) == []


def test_the_trend_handler_records_the_kinds_reading() -> None:
    raw = {"probeset": {"levels": [21.5, 22.0]}}
    trends = TempTrendsRegistry(window_size=24)

    make_temp_trends_handler(trends, _registry(**raw))(MagicMock(), _poll(raw))

    assert trends.device_count == 1
    assert len(trends.get_reports(DEVICE)) == 1


def test_the_trend_handler_skips_a_node_with_no_reading() -> None:
    raw = {"probeset": {"levels": []}}
    trends = TempTrendsRegistry(window_size=24)

    make_temp_trends_handler(trends, _registry(**raw))(MagicMock(), _poll(raw))

    assert trends.device_count == 0


def test_the_field_summary_takes_the_kinds_reading() -> None:
    raw = {"probeset": {"levels": [30.0, 31.0]}}
    bucket = MagicMock()
    window = MagicMock()
    window.get_bucket.return_value = bucket

    make_field_summary_handler(window, _registry(**raw))(MagicMock(), _poll(raw))

    bucket.update.assert_called_once_with([30.0, 31.0])


def test_the_field_summary_skips_a_node_no_kind_reads() -> None:
    raw = {NODE_SET: {"uptime": 5}}
    window = MagicMock()

    make_field_summary_handler(window, _registry(**raw))(MagicMock(), _poll(raw))

    window.get_bucket.assert_not_called()


def test_an_offline_poll_records_nothing() -> None:
    trends = TempTrendsRegistry(window_size=24)
    window = MagicMock()
    registry = _registry(probeset={"levels": [21.5]})

    make_temp_trends_handler(trends, registry)(MagicMock(), _poll(None))
    make_field_summary_handler(window, registry)(MagicMock(), _poll(None))

    assert trends.device_count == 0
    window.get_bucket.assert_not_called()
