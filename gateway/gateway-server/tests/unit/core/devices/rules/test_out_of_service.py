# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device is out of service only by an act its kind defines, read from what the node reports."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.devices.rules import device_classification as dc
from src.core.devices.rules.device_classification import CORE_DEVICE_KINDS, DeviceKind
from src.core.devices.rules.operational_rules import is_node_administratively_enabled, is_out_of_service

pytestmark = pytest.mark.unit


def _parked(feature_data: Any) -> bool:
    return (feature_data("gaugectl") or {}).get("parked") is True


@pytest.fixture(autouse=True)
def gauge_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """The core's kinds and a gauge whose operator parks it with ``gaugectl.parked``."""
    gauge = DeviceKind("rain_gauge", "envsensor", 10, out_of_service=_parked)
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in (*CORE_DEVICE_KINDS, gauge)})


class _Node:
    def __init__(self, **sets: dict[str, Any]) -> None:
        self._sets = sets

    def get_feature_data(self, name: str) -> dict[str, Any] | None:
        return self._sets.get(name)


def test_the_kinds_act_takes_a_device_out_of_service() -> None:
    assert is_out_of_service({"gaugectl": {"parked": True}}.get) is True
    assert is_node_administratively_enabled(_Node(gaugectl={"parked": True})) is False


def test_a_device_reporting_none_of_the_acts_sets_is_in_service() -> None:
    assert is_out_of_service({"envsns": {"temp": 21.0}}.get) is False
    assert is_node_administratively_enabled(_Node(envsns={"temp": 21.0})) is True
    assert is_node_administratively_enabled(None) is True


def test_a_kind_with_no_act_never_takes_a_device_out(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dc, "_device_kinds", {k.kind: k for k in CORE_DEVICE_KINDS})
    assert is_out_of_service({"gaugectl": {"parked": True}}.get) is False
