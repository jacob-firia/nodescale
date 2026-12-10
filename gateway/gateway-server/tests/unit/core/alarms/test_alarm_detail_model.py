# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm detail model a product serves (the ``alarm_detail`` response model slot).

A test pack whose threshold source records which gauge tripped each alarm,
and computes the deepest reading when its detail is read, declares both
fields on a subclass of the core's model. The alarm detail carries them for
that product, and for no other.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from src.composition.contract import PackRegistration
from src.composition.pack_registries import reset_to
from src.core.alarms.use_cases.queries.build_alarm_detail import build_alarm_detail
from src.core.alarms.use_cases.schemas.alarm_detail_model import alarm_detail_model, alarm_history_response_model
from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail, AlarmHistoryResponse

pytestmark = pytest.mark.unit


class BuoyAlarmDetail(AlarmDetail):
    """A buoy's alarm, with the gauge that tripped it and the deepest reading now."""

    gauge: int | None = None
    deepest: float | None = None


class _Thresholds:
    """A threshold cache whose source adds the deepest reading to every detail."""

    def get_threshold(self, node_id: str, alarm_id: int) -> dict[str, Any] | None:
        return None

    def alarm_detail(self, threshold: Any, record: Any, readings: Any) -> dict[str, Any]:
        return {"deepest": None if readings is None else max(readings), "sensor_id": 99}


def _record(**overrides: Any) -> dict[str, Any]:
    record = {
        "id": "a-1",
        "alarm_id": 0,
        "started_at": datetime(2026, 1, 1, tzinfo=UTC),
        "alarm_type": "high_temperature",
        "feature_set": "buoy",
        "sensor_channel": 1,
        "gauge": 2,
    }
    record.update(overrides)
    return record


def test_without_a_pack_model_the_core_s_is_served() -> None:
    reset_to([])

    detail = build_alarm_detail("node-1", "Buoy 1", _record(), [1.0, 3.0], _Thresholds())

    assert alarm_detail_model() is AlarmDetail
    assert alarm_history_response_model() is AlarmHistoryResponse
    assert type(detail) is AlarmDetail
    assert "gauge" not in detail.model_dump()


def test_a_pack_s_model_carries_the_recorded_and_computed_fields() -> None:
    reset_to([PackRegistration(id="buoy", response_models={"alarm_detail": BuoyAlarmDetail})])

    detail = build_alarm_detail("node-1", "Buoy 1", _record(), [1.0, 3.0], _Thresholds())

    assert type(detail) is BuoyAlarmDetail
    assert (detail.gauge, detail.deepest) == (2, 3.0)
    # The source never replaces a field the core fills.
    assert detail.sensor_id == 1


def test_the_history_response_holds_the_pack_s_model_under_the_core_s_name() -> None:
    reset_to([PackRegistration(id="buoy", response_models={"alarm_detail": BuoyAlarmDetail})])

    history = alarm_history_response_model()
    detail = build_alarm_detail("node-1", "Buoy 1", _record(), None, _Thresholds())
    response = history(alarms=[detail], total=1, has_more=False)

    assert history.__name__ == "AlarmHistoryResponse"
    assert history.__doc__ == AlarmHistoryResponse.__doc__
    assert issubclass(history, AlarmHistoryResponse)
    assert response.model_dump()["alarms"][0]["gauge"] == 2
    schema = history.model_json_schema()
    assert schema["$defs"]["BuoyAlarmDetail"]["properties"]["gauge"]


def test_the_core_model_is_served_again_after_a_reset() -> None:
    reset_to([PackRegistration(id="buoy", response_models={"alarm_detail": BuoyAlarmDetail})])
    reset_to([])

    assert alarm_detail_model() is AlarmDetail
