# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for the four structured-channel ring/repo emitters.

Each test synthesises one ring/repo append and asserts caplog captures exactly
one log record on the right logger name with the expected payload keys.
"""

from __future__ import annotations

import logging
import time

import pytest

from src.core.observability.error_record import ErrorRecord
from src.core.observability.severity import Severity
from src.infrastructure.logging.ring_emitters import ErrorStoreEmitter

pytestmark = pytest.mark.unit


@pytest.fixture
def emitter(caplog):
    caplog.set_level(logging.DEBUG, logger="error")
    return ErrorStoreEmitter()


def test_error_store_emitter_emits_one_record_per_error(emitter, caplog):
    record = ErrorRecord(
        timestamp=time.time(),
        error_code="coap_timeout",
        severity=Severity.HIGH,
        component="mesh.gateway",
        message="Poll node timeout",
        request_id="",
        traceback_lines=[],
        context={"mac": "00:00:5E:EF:10:00:00:A5", "consecutive_failures": 3},
    )
    emitter.on_error_recorded(record)

    matching = [r for r in caplog.records if r.name == "error.coap_timeout"]
    assert len(matching) == 1
    assert matching[0].levelno == logging.ERROR
    payload = matching[0].msg
    assert isinstance(payload, dict)
    assert payload["component"] == "mesh.gateway"
    assert payload["severity"] == "HIGH"
    assert payload["context"] == {"mac": "00:00:5E:EF:10:00:00:A5", "consecutive_failures": 3}
    assert "traceback_lines" not in payload  # stays in ring, not in cloud


def test_error_store_emitter_severity_to_log_level(emitter, caplog):
    """LOW/MEDIUM → WARNING; HIGH/CRITICAL → ERROR."""
    severities = [
        (Severity.LOW, logging.WARNING),
        (Severity.MEDIUM, logging.WARNING),
        (Severity.HIGH, logging.ERROR),
        (Severity.CRITICAL, logging.ERROR),
    ]
    for sev, expected_level in severities:
        caplog.clear()
        record = ErrorRecord(
            timestamp=time.time(),
            error_code="test_code",
            severity=sev,
            component="test",
            message="",
            request_id="",
            traceback_lines=[],
            context={},
        )
        emitter.on_error_recorded(record)
        assert caplog.records[0].levelno == expected_level, f"failed for {sev}"


def test_error_store_emitter_catches_own_exceptions(emitter, caplog):
    """An emitter raising must not crash the producer."""
    emitter.on_error_recorded(None)  # type: ignore[arg-type]
    matching = [r for r in caplog.records if r.name.startswith("error.")]
    assert len(matching) == 0


from src.infrastructure.logging.ring_emitters import AuditLogEmitter  # noqa: E402


def test_audit_log_emitter_known_action(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    emitter = AuditLogEmitter()
    emitter.on_audit_written(
        action="decommission_node",
        target="node:N-10",
        user="alice@example.com",
        details={"reason": "operator"},
    )
    matching = [r for r in caplog.records if r.name == "audit.decommission_node"]
    assert len(matching) == 1
    assert matching[0].levelno == logging.INFO
    payload = matching[0].msg
    assert payload == {
        "action": "decommission_node",
        "target": "node:N-10",
        "user": "alice@example.com",
        "details": {"reason": "operator"},
    }


def test_audit_log_emitter_unknown_action_uses_fallback(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    emitter = AuditLogEmitter()
    emitter.on_audit_written(
        action="custom_thing",
        target="x",
        user="y",
        details={},
    )
    matching = [r for r in caplog.records if r.name == "audit.custom_thing"]
    assert len(matching) == 1


# ── CommandLifecycleEmitter ───────────────────────────────────────────────────

from datetime import UTC, datetime  # noqa: E402
from uuid import uuid4  # noqa: E402

from src.core.devices.use_cases.commands.command import Command  # noqa: E402
from src.core.observability.use_cases.event_kind import (  # noqa: E402
    CancellationContract,
    CommandKind,
    CommandStatus,
)
from src.core.observability.use_cases.source_taxonomy import (  # noqa: E402
    SourceKind,
    SourceSubsystem,
)
from src.infrastructure.logging.ring_emitters import CommandLifecycleEmitter  # noqa: E402


def _cmd(
    *,
    status: CommandStatus = CommandStatus.PENDING,
    source_kind: SourceKind = SourceKind.OPERATOR,
    message: str | None = None,
    client_ip: str | None = None,
    auth_source: str | None = None,
) -> Command:
    return Command(
        command_id=uuid4(),
        created_at=datetime.now(UTC),
        finished_at=None,
        kind=CommandKind.FLEET_SET_PROPERTIES,
        source_kind=source_kind,
        source_subsystem=SourceSubsystem.FLEET_WIZARD,
        source_actor="alice@example.com",
        target_set=("N-10",),
        parameters={},
        status=status,
        cancellation_contract=CancellationContract.SOFT_TICK,
        message=message,
        client_ip=client_ip,
        auth_source=auth_source,
    )


@pytest.mark.parametrize(
    ("status", "expected_level"),
    [
        (CommandStatus.PENDING, logging.DEBUG),
        (CommandStatus.IN_PROGRESS, logging.DEBUG),
        (CommandStatus.COMPLETED, logging.INFO),
        (CommandStatus.PARTIAL, logging.WARNING),
        (CommandStatus.FAILED, logging.WARNING),
        (CommandStatus.CANCELLED, logging.INFO),
    ],
)
def test_command_lifecycle_emitter_level_per_status(caplog, status, expected_level):
    caplog.set_level(logging.DEBUG, logger="audit")
    caplog.set_level(logging.DEBUG, logger="event")
    cmd = _cmd(status=status)
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.PENDING, status)
    relevant = [r for r in caplog.records if r.name.endswith("command_lifecycle")]
    assert len(relevant) == 1
    assert relevant[0].levelno == expected_level


def test_command_lifecycle_operator_routes_to_audit(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    cmd = _cmd(source_kind=SourceKind.OPERATOR)
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.PENDING, CommandStatus.COMPLETED)
    assert caplog.records[0].name == "audit.command_lifecycle"


def test_command_lifecycle_system_routes_to_event(caplog):
    caplog.set_level(logging.DEBUG, logger="event")
    cmd = _cmd(source_kind=SourceKind.SYSTEM)
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.PENDING, CommandStatus.COMPLETED)
    assert caplog.records[0].name == "event.command_lifecycle"


def test_command_lifecycle_payload_keys(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    cmd = _cmd(source_kind=SourceKind.OPERATOR, message="some error")
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.IN_PROGRESS, CommandStatus.FAILED)
    relevant = [r for r in caplog.records if r.name.endswith("command_lifecycle")]
    assert len(relevant) == 1
    payload = relevant[0].msg
    assert isinstance(payload, dict)
    assert "command_id" in payload
    assert payload["kind"] == CommandKind.FLEET_SET_PROPERTIES.value
    assert payload["status"] == CommandStatus.FAILED.value
    assert payload["prev_status"] == CommandStatus.IN_PROGRESS.value
    assert payload["source_kind"] == SourceKind.OPERATOR.value
    assert payload["error_message"] == "some error"
    assert "target_set" in payload


def test_command_lifecycle_none_message_elided(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    cmd = _cmd(source_kind=SourceKind.OPERATOR, message=None)
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.PENDING, CommandStatus.COMPLETED)
    relevant = [r for r in caplog.records if r.name.endswith("command_lifecycle")]
    payload = relevant[0].msg
    assert "error_message" not in payload


# ── DeviceEventEmitter ───────────────────────────────────────────────────────

from src.core.observability.use_cases.device_event import DeviceEvent  # noqa: E402
from src.core.observability.use_cases.event_kind import EventKind, Outcome  # noqa: E402
from src.infrastructure.logging.ring_emitters import DeviceEventEmitter  # noqa: E402


def _device_event(
    *,
    event_kind: EventKind = EventKind.COMMAND_ISSUED,
    source_kind: SourceKind = SourceKind.OPERATOR,
    outcome: Outcome = Outcome.SENT,
    message: str | None = None,
    client_ip: str | None = None,
    auth_source: str | None = None,
) -> DeviceEvent:
    return DeviceEvent(
        event_id=uuid4(),
        timestamp=datetime.now(UTC),
        device_id="N-10",
        event_kind=event_kind,
        feature_set="envsns",
        property_name="mode",
        value="MANUAL",
        previous_value="AUTO",
        source_kind=source_kind,
        source_subsystem=SourceSubsystem.FLEET_WIZARD,
        source_actor="alice@example.com",
        request_id="cmd:abc",
        outcome=outcome,
        message=message,
        client_ip=client_ip,
        auth_source=auth_source,
    )


def test_device_event_operator_command_routes_to_audit(caplog):
    caplog.set_level(logging.DEBUG, logger="audit")
    DeviceEventEmitter().on_device_event(_device_event())
    matching = [r for r in caplog.records if r.name == "audit.command_issued"]
    assert len(matching) == 1
    payload = matching[0].msg
    assert payload["request_id"] == "cmd:abc"
    assert payload["source_actor"] == "alice@example.com"
    assert payload["feature_set"] == "envsns"
    assert payload["property_name"] == "mode"
    assert payload["value"] == "MANUAL"
    assert payload["previous_value"] == "AUTO"


def test_device_event_system_command_routes_to_event(caplog):
    caplog.set_level(logging.DEBUG, logger="event")
    DeviceEventEmitter().on_device_event(_device_event(source_kind=SourceKind.SYSTEM))
    assert any(r.name == "event.command_issued" for r in caplog.records)


def test_device_event_command_failed_is_error_level(caplog):
    caplog.set_level(logging.DEBUG, logger="error")
    DeviceEventEmitter().on_device_event(_device_event(event_kind=EventKind.COMMAND_FAILED, outcome=Outcome.ERROR))
    matching = [r for r in caplog.records if r.name == "error.command_failed"]
    assert len(matching) == 1
    assert matching[0].levelno == logging.ERROR


def test_device_event_property_error_is_warning_level(caplog):
    caplog.set_level(logging.DEBUG, logger="error")
    DeviceEventEmitter().on_device_event(_device_event(event_kind=EventKind.PROPERTY_ERROR, outcome=Outcome.ERROR))
    matching = [r for r in caplog.records if r.name == "error.property_error"]
    assert len(matching) == 1
    assert matching[0].levelno == logging.WARNING


def test_device_event_property_sent_is_debug_level(caplog):
    caplog.set_level(logging.DEBUG, logger="event")
    DeviceEventEmitter().on_device_event(_device_event(event_kind=EventKind.PROPERTY_SENT, outcome=Outcome.SENT))
    matching = [r for r in caplog.records if r.name == "event.property_sent"]
    assert len(matching) == 1
    assert matching[0].levelno == logging.DEBUG


def test_device_event_reported_change_is_suppressed(caplog):
    caplog.set_level(logging.DEBUG, logger="event")
    caplog.set_level(logging.DEBUG, logger="audit")
    DeviceEventEmitter().on_device_event(_device_event(event_kind=EventKind.REPORTED_CHANGE, outcome=Outcome.OBSERVED))
    relevant = [r for r in caplog.records if r.name.startswith(("audit.", "event.", "error."))]
    assert len(relevant) == 0


def test_device_event_emitter_swallows_exceptions(caplog):
    DeviceEventEmitter().on_device_event(None)  # type: ignore[arg-type]
    relevant = [r for r in caplog.records if r.name.startswith(("audit.", "event.", "error."))]
    assert len(relevant) == 0


# ── Operator attribution (client_ip / auth_source) ───────────────────────────


def test_device_event_includes_attribution_when_set(caplog):
    """An operator command with IP + auth_source surfaces both in the cloud log line."""
    caplog.set_level(logging.DEBUG, logger="audit")
    DeviceEventEmitter().on_device_event(_device_event(client_ip="10.0.2.37", auth_source="cloud"))
    payload = next(r for r in caplog.records if r.name == "audit.command_issued").msg
    assert payload["source_actor"] == "alice@example.com"
    assert payload["client_ip"] == "10.0.2.37"
    assert payload["auth_source"] == "cloud"


def test_device_event_omits_attribution_when_none(caplog):
    """Non-attributed events (sync re-emits) carry neither key — same as source_actor."""
    caplog.set_level(logging.DEBUG, logger="audit")
    DeviceEventEmitter().on_device_event(_device_event())  # client_ip / auth_source default None
    payload = next(r for r in caplog.records if r.name == "audit.command_issued").msg
    assert "client_ip" not in payload
    assert "auth_source" not in payload


def test_command_lifecycle_includes_attribution(caplog):
    """Engine-path commands carry IP + auth_source on the lifecycle log line."""
    caplog.set_level(logging.DEBUG, logger="audit")
    cmd = _cmd(source_kind=SourceKind.OPERATOR, client_ip="10.0.2.37", auth_source="session")
    CommandLifecycleEmitter().on_status_change(cmd, CommandStatus.PENDING, CommandStatus.COMPLETED)
    payload = next(r for r in caplog.records if r.name.endswith("command_lifecycle")).msg
    assert payload["client_ip"] == "10.0.2.37"
    assert payload["auth_source"] == "session"
