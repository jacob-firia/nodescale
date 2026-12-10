# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device's active alarms name their rule and its cause only for a threshold board's alarms.

A board whose alarm ids are the rules of the node's alarm thresholds says so
(``AlarmBoard.threshold_rules``). An alarm of such a board carries its rule
(its alarm id) and what set it off (its causality) on the device detail; an
alarm of any other board carries neither. These tests register a threshold
board and a plain board of their own.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.alarms.boards import AlarmBoard
from src.core.alarms.catalog import DEFAULT_ALARM_CATALOG, AlarmCatalogEntry, register_alarm_catalogs
from src.core.devices.use_cases.queries.build_node_detail import build_active_alarms

pytestmark = pytest.mark.unit

NODE = "WP-RULES"


class _ThresholdBoard(AlarmBoard):
    threshold_rules = True


@pytest.fixture(autouse=True)
def _boards(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(DEFAULT_ALARM_CATALOG, "_entries", dict(DEFAULT_ALARM_CATALOG._entries))
    register_alarm_catalogs(
        [
            AlarmCatalogEntry(feature_set="probe", board=_ThresholdBoard()),
            AlarmCatalogEntry(feature_set="plain", board=AlarmBoard()),
        ]
    )


def _alarm(feature_set: str, alarm_id: int, *, node_id: str = NODE) -> tuple[tuple[str, str, int], Any]:
    state = SimpleNamespace(
        id=f"{feature_set}-{alarm_id}",
        alarm_type="high_temperature",
        message="Level high",
        started_at=datetime(2026, 1, 1, tzinfo=UTC),
        acknowledged=False,
        sensor_channel=0,
        current_value=41.0,
        returned_to_normal=False,
        feature_set=feature_set,
        alarm_id=alarm_id,
        causality="rate",
    )
    return (node_id, feature_set, alarm_id), state


def _manager(*alarms: tuple[tuple[str, str, int], Any]) -> Any:
    return SimpleNamespace(active_alarms=dict(alarms))


def test_a_threshold_boards_alarm_names_its_rule_and_cause() -> None:
    (alarm,) = build_active_alarms(NODE, _manager(_alarm("probe", 3)))

    assert (alarm.rule_id, alarm.causality) == (3, "rate")


def test_another_boards_alarm_names_neither() -> None:
    (alarm,) = build_active_alarms(NODE, _manager(_alarm("plain", 3)))

    assert (alarm.rule_id, alarm.causality) == (None, None)


def test_an_alarm_of_a_board_no_catalog_registers_names_neither() -> None:
    (alarm,) = build_active_alarms(NODE, _manager(_alarm("unregistered", 1)))

    assert (alarm.rule_id, alarm.causality) == (None, None)


def test_only_the_nodes_own_alarms_are_listed() -> None:
    alarms = build_active_alarms(NODE, _manager(_alarm("probe", 1), _alarm("probe", 2, node_id="WP-OTHER")))

    assert [a.id for a in alarms] == ["probe-1"]
