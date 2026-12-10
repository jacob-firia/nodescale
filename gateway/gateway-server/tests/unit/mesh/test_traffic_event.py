# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for TrafficEvent dataclasses."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.mesh.traffic_event import (
    CoAPCommandAckEvent,
    CoAPCommandQueuedEvent,
    CoAPCommandSentEvent,
    CoAPErrorEvent,
    CoAPRequestEvent,
    CoAPResponseEvent,
    CoAPTimeoutEvent,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def fixed_ts() -> datetime:
    return datetime(2026, 5, 8, 12, 34, 56, tzinfo=UTC)


class TestRequestEvent:
    def test_to_dict_minimal(self, fixed_ts: datetime) -> None:
        event = CoAPRequestEvent(
            ts=fixed_ts,
            uri="coap://[fe80::1]/s/temp",
            func="get",
            args_size=42,
            has_desired=False,
        )
        d = event.to_dict()
        assert d == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "req",
            "uri": "coap://[fe80::1]/s/temp",
            "func": "get",
            "args_size": 42,
            "has_desired": False,
        }

    def test_to_dict_includes_args_when_present(self, fixed_ts: datetime) -> None:
        event = CoAPRequestEvent(
            ts=fixed_ts,
            uri="coap://[fe80::1]/s/temp",
            func="get",
            args_size=42,
            has_desired=True,
            args=[{"envsns": {"temp_high": 21.5}}],
        )
        d = event.to_dict()
        assert d["args"] == [{"envsns": {"temp_high": 21.5}}]
        assert d["has_desired"] is True

    def test_to_dict_omits_args_when_none(self, fixed_ts: datetime) -> None:
        event = CoAPRequestEvent(
            ts=fixed_ts,
            uri="u",
            func="get",
            args_size=0,
            has_desired=False,
            args=None,
        )
        assert "args" not in event.to_dict()


class TestResponseEvent:
    def test_to_dict_with_decoded_response(self, fixed_ts: datetime) -> None:
        event = CoAPResponseEvent(
            ts=fixed_ts,
            uri="coap://[fe80::1]/s/temp",
            func="get",
            code="CONTENT",
            payload_size=128,
            latency_ms=12.34,
            response={"envsns": {"air_temp": 21.0}},
        )
        d = event.to_dict()
        assert d == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "resp",
            "uri": "coap://[fe80::1]/s/temp",
            "func": "get",
            "code": "CONTENT",
            "payload_size": 128,
            "latency_ms": 12.34,
            "response": {"envsns": {"air_temp": 21.0}},
        }

    def test_to_dict_omits_response_when_none(self, fixed_ts: datetime) -> None:
        event = CoAPResponseEvent(
            ts=fixed_ts,
            uri="u",
            func="get",
            code="NO_CONTENT",
            payload_size=0,
            latency_ms=5.0,
            response=None,
        )
        assert "response" not in event.to_dict()


class TestTimeoutEvent:
    def test_to_dict(self, fixed_ts: datetime) -> None:
        event = CoAPTimeoutEvent(
            ts=fixed_ts,
            uri="u",
            func="get",
            timeout_ms=2000.0,
        )
        assert event.to_dict() == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "timeout",
            "uri": "u",
            "func": "get",
            "timeout_ms": 2000.0,
        }


class TestErrorEvent:
    def test_to_dict(self, fixed_ts: datetime) -> None:
        event = CoAPErrorEvent(
            ts=fixed_ts,
            uri="u",
            func="get",
            error_type="network_error",
            error="connection refused",
        )
        assert event.to_dict() == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "error",
            "uri": "u",
            "func": "get",
            "error_type": "network_error",
            "error": "connection refused",
        }


class TestCommandQueuedEvent:
    def test_to_dict_uses_property_names_only(self, fixed_ts: datetime) -> None:
        event = CoAPCommandQueuedEvent(
            ts=fixed_ts,
            uri="u",
            node_id="aabbcc",
            feature_set="envsns",
            properties=["led", "fan"],
        )
        assert event.to_dict() == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "cmd_queued",
            "uri": "u",
            "node_id": "aabbcc",
            "feature_set": "envsns",
            "properties": ["led", "fan"],
        }


class TestCommandSentEvent:
    def test_to_dict_includes_property_values(self, fixed_ts: datetime) -> None:
        event = CoAPCommandSentEvent(
            ts=fixed_ts,
            uri="u",
            node_id="aabbcc",
            feature_set="envsns",
            properties={"led": 1, "fan": 0},
        )
        assert event.to_dict() == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "cmd_sent",
            "uri": "u",
            "node_id": "aabbcc",
            "feature_set": "envsns",
            "properties": {"led": 1, "fan": 0},
        }


class TestCommandAckEvent:
    def test_to_dict_with_acknowledged_state(self, fixed_ts: datetime) -> None:
        event = CoAPCommandAckEvent(
            ts=fixed_ts,
            uri="u",
            node_id="aabbcc",
            feature_set="envsns",
            latency_ms=42.5,
            properties_sent={"led": 1},
            acknowledged_state={"led": 1},
        )
        assert event.to_dict() == {
            "ts": "2026-05-08T12:34:56+00:00",
            "type": "cmd_ack",
            "uri": "u",
            "node_id": "aabbcc",
            "feature_set": "envsns",
            "latency_ms": 42.5,
            "properties_sent": {"led": 1},
            "acknowledged_state": {"led": 1},
        }

    def test_to_dict_omits_acknowledged_state_when_none(self, fixed_ts: datetime) -> None:
        event = CoAPCommandAckEvent(
            ts=fixed_ts,
            uri="u",
            node_id="m",
            feature_set="envsns",
            latency_ms=1.0,
            properties_sent={"led": 1},
            acknowledged_state=None,
        )
        assert "acknowledged_state" not in event.to_dict()


class TestImmutability:
    def test_request_event_is_frozen(self, fixed_ts: datetime) -> None:
        event = CoAPRequestEvent(
            ts=fixed_ts,
            uri="u",
            func="get",
            args_size=0,
            has_desired=False,
        )
        with pytest.raises((AttributeError, TypeError)):
            event.uri = "other"  # type: ignore[misc]
