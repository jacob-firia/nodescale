# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector and the telemetry rail describe each alarm transition the same way.

Both listen to one AlarmRegistry, as the running gateway wires them, and each turns every
transition into a record of its own. The fields they share (the alarm's ids, label, tier, state
and times) must agree on every transition; only each wire's own names and extra fields differ.
The board here gives its alarm a tier in its catalog that its type alone would not, so a record
that classifies without the alarm shows a different tier.
"""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, cast

import pytest

from src.core.alarms import catalog
from src.core.alarms.catalog import AlarmCatalogEntry, register_alarm_catalogs
from src.core.alarms.use_cases.alarm_manager import AlarmEvent, AlarmRegistry
from src.core.devices.node_queries import resolve_device_identity
from src.infrastructure.connector import wiring
from src.infrastructure.tasks.telemetry_emitters import AlarmEventTelemetryEmitter

pytestmark = pytest.mark.unit

_LOGGER = "telemetry.alarm_event"
_FEATURE_SET = "acme_board"
_SHARED = (
    "node_id",
    "device_name",
    "feature_set",
    "alarm_id",
    "alarm_type",
    "label",
    "severity",
    "occurrence_count",
    "started_at",
    "tripped_at",
    "returned_to_normal",
    "rtn_at",
    "acknowledged",
    "acknowledged_at",
)


@pytest.fixture(autouse=True)
def _board(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog.DEFAULT_ALARM_CATALOG, "_entries", {})
    register_alarm_catalogs(
        [
            AlarmCatalogEntry(
                feature_set=_FEATURE_SET,
                type_map={0: "acme_door_open"},
                messages={0: "Door open"},
                count=1,
                severities={0: "critical"},
            )
        ]
    )


def _event(*, active: bool) -> AlarmEvent:
    return AlarmEvent(
        node_id="node-1",
        alarm_id=0,
        is_active=active,
        causality="binary",
        event_type="alarm_active" if active else "alarm_rtn",
        feature_set=_FEATURE_SET,
        message="Door open" if active else "",
    )


def _connector_records(registry: AlarmRegistry) -> list[tuple[str, dict[str, Any]]]:
    sent: list[tuple[str, dict[str, Any]]] = []
    service = SimpleNamespace(
        settings=SimpleNamespace(enabled=True), on_alarm=lambda transition, record: sent.append((transition, record))
    )
    registry.add_transition_listener(wiring._alarm_listener(service, None))  # type: ignore[arg-type]
    return sent


def _wire(caplog: pytest.LogCaptureFixture) -> tuple[AlarmRegistry, list[tuple[str, dict[str, Any]]]]:
    caplog.set_level(logging.INFO, logger=_LOGGER)
    registry = AlarmRegistry(history_duration_hours=24)
    AlarmEventTelemetryEmitter(registry, identity=lambda wid: resolve_device_identity(None, wid)).register()
    return registry, _connector_records(registry)


def _assert_agree(
    caplog: pytest.LogCaptureFixture, connector: list[tuple[str, dict[str, Any]]]
) -> list[dict[str, Any]]:
    telemetry = [cast("dict[str, Any]", r.msg)["data"] for r in caplog.records if r.name == _LOGGER]
    assert len(telemetry) == len(connector)
    for line, (_, record) in zip(telemetry, connector, strict=True):
        assert {k: record[k] for k in _SHARED} == {k: line[k] for k in _SHARED}
        assert record["uuid"] == line["alarm_uuid"]
    return telemetry


def test_both_wires_agree_through_trip_clear_and_ack(caplog: pytest.LogCaptureFixture) -> None:
    registry, connector = _wire(caplog)

    manager = registry.get_or_create("node-1")
    manager.process_alarm_events([_event(active=True)])
    manager.process_alarm_events([_event(active=False)])
    alarm = manager.active_alarms[("node-1", _FEATURE_SET, 0)]
    manager.acknowledge_alarm_by_id("node-1", alarm.id, "owner")

    telemetry = _assert_agree(caplog, connector)
    assert [t["transition"] for t in telemetry] == ["trip", "rtn", "ack"]
    assert [transition for transition, _ in connector] == ["raise", "clear", "ack"]
    assert {line["alarm_uuid"] for line in telemetry} == {alarm.id}
    assert {line["severity"] for line in telemetry} == {"critical"}


def test_both_wires_mark_a_system_clear_acknowledged(caplog: pytest.LogCaptureFixture) -> None:
    registry, connector = _wire(caplog)

    manager = registry.get_or_create("node-1")
    manager.process_alarm_events([_event(active=True)])
    manager.auto_clear_alarm("node-1", _FEATURE_SET, 0, "system:test")

    telemetry = _assert_agree(caplog, connector)
    assert [transition for transition, _ in connector] == ["raise", "clear"]
    assert telemetry[-1]["acknowledged"] is True
    assert telemetry[-1]["returned_to_normal"] is True
