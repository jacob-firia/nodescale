# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Characterization tests for CoAPTrafficLogger.

These tests capture the current behavior of CoAPTrafficLogger as a safety
net for the RingBuffer refactor. They exercise every log_* method, the
filter+sort+paginate behavior of get_entries, and capacity eviction.
"""

from __future__ import annotations

import pytest

from src.mesh.traffic_logger import CoAPTrafficLogger

pytestmark = pytest.mark.unit


def _types(entries: list[dict]) -> list[str]:
    return [e["type"] for e in entries]


class TestLogRequest:
    def test_appends_request_event_with_required_fields(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(
            uri="coap://[fe80::1]/s/temp",
            func_name="get",
            args=[],
            args_size=42,
        )
        entries, total, _ = logger.get_entries(order="asc")
        assert total == 1
        e = entries[0]
        assert e["type"] == "req"
        assert e["uri"] == "coap://[fe80::1]/s/temp"
        assert e["func"] == "get"
        assert e["args_size"] == 42
        assert e["has_desired"] is False
        assert "ts" in e

    def test_includes_args_when_provided(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(
            uri="u",
            func_name="set",
            args=[{"envsns": {"x": 1}}],
            args_size=10,
            has_desired_props=True,
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["args"] == [{"envsns": {"x": 1}}]
        assert e["has_desired"] is True

    def test_omits_args_when_empty_list(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(uri="u", func_name="get", args=[], args_size=0)
        entries, _, _ = logger.get_entries(order="asc")
        assert "args" not in entries[0]


class TestLogResponse:
    def test_appends_response_with_decoded(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_response(
            uri="u",
            func_name="get",
            response_code="CONTENT",
            payload_size=128,
            latency_ms=12.348,
            decoded_response={"k": 1},
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "resp"
        assert e["code"] == "CONTENT"
        assert e["payload_size"] == 128
        assert e["latency_ms"] == 12.35  # rounded to 2 decimals
        assert e["response"] == {"k": 1}

    def test_omits_response_when_none(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_response(
            uri="u",
            func_name="get",
            response_code="NO_CONTENT",
            payload_size=0,
            latency_ms=1.0,
        )
        entries, _, _ = logger.get_entries(order="asc")
        assert "response" not in entries[0]


class TestLogTimeout:
    def test_timeout_event(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_timeout(uri="u", func_name="get", timeout_ms=2000.123)
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "timeout"
        assert e["timeout_ms"] == 2000.12  # rounded to 2 decimals


class TestLogError:
    def test_error_event(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_error(
            uri="u",
            func_name="get",
            error_type="network_error",
            error_message="boom",
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "error"
        assert e["error_type"] == "network_error"
        assert e["error"] == "boom"


class TestCommandLifecycle:
    def test_log_command_queued_stores_keys_only(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_command_queued(
            uri="u",
            node_id="m",
            feature_set="envsns",
            properties={"led": 1, "fan": 0},
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "cmd_queued"
        assert sorted(e["properties"]) == ["fan", "led"]

    def test_log_command_sent_stores_values(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_command_sent(
            uri="u",
            node_id="m",
            feature_set="envsns",
            properties={"led": 1, "fan": 0},
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "cmd_sent"
        assert e["properties"] == {"led": 1, "fan": 0}

    def test_log_command_ack_includes_state(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_command_ack(
            uri="u",
            node_id="m",
            feature_set="envsns",
            latency_ms=42.567,
            properties_sent={"led": 1},
            acknowledged_state={"led": 1},
        )
        entries, _, _ = logger.get_entries(order="asc")
        e = entries[0]
        assert e["type"] == "cmd_ack"
        assert e["latency_ms"] == 42.57  # rounded
        assert e["acknowledged_state"] == {"led": 1}

    def test_log_command_ack_omits_state_when_none(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_command_ack(
            uri="u",
            node_id="m",
            feature_set="envsns",
            latency_ms=1.0,
            properties_sent={"led": 1},
        )
        entries, _, _ = logger.get_entries(order="asc")
        assert "acknowledged_state" not in entries[0]


class TestGetEntriesFiltering:
    def test_filter_by_log_type(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(uri="u", func_name="get", args=[], args_size=0)
        logger.log_timeout(uri="u", func_name="get", timeout_ms=1.0)
        logger.log_response(
            uri="u",
            func_name="get",
            response_code="C",
            payload_size=0,
            latency_ms=1.0,
        )
        page, _, _ = logger.get_entries(log_type="timeout", order="asc")
        assert _types(page) == ["timeout"]

    def test_filter_by_uri_substring(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(
            uri="coap://[fe80::1]/s/temp",
            func_name="get",
            args=[],
            args_size=0,
        )
        logger.log_request(
            uri="coap://[fe80::2]/s/flow",
            func_name="get",
            args=[],
            args_size=0,
        )
        page, _, _ = logger.get_entries(uri="temp", order="asc")
        assert len(page) == 1
        assert "temp" in page[0]["uri"]

    def test_filter_by_since_iso_string(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        logger.log_request(uri="u1", func_name="get", args=[], args_size=0)
        # Capture timestamp between events.
        first_entries, _, _ = logger.get_entries(order="asc")
        cutoff_iso = first_entries[0]["ts"]
        logger.log_request(uri="u2", func_name="get", args=[], args_size=0)
        # `since` is inclusive (>=) on string compare.
        page, _, _ = logger.get_entries(since=cutoff_iso, order="asc")
        uris = [e["uri"] for e in page]
        assert "u2" in uris


class TestGetEntriesPagination:
    def test_default_returns_desc_order(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        for i in range(3):
            logger.log_request(
                uri=f"u{i}",
                func_name="get",
                args=[],
                args_size=i,
            )
        page, total, _ = logger.get_entries()
        # Default order is descending by ts; oldest is u0 → newest u2.
        assert total == 3
        assert page[0]["uri"] == "u2"
        assert page[-1]["uri"] == "u0"

    def test_limit_offset_has_more(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        for i in range(5):
            logger.log_request(
                uri=f"u{i}",
                func_name="get",
                args=[],
                args_size=i,
            )
        page, total, has_more = logger.get_entries(limit=2, offset=0, order="asc")
        assert total == 5
        assert has_more is True
        assert len(page) == 2
        assert page[0]["uri"] == "u0"

    def test_no_limit_returns_all(self) -> None:
        logger = CoAPTrafficLogger(maxlen=10)
        for i in range(3):
            logger.log_request(
                uri=f"u{i}",
                func_name="get",
                args=[],
                args_size=i,
            )
        page, total, has_more = logger.get_entries(order="asc")
        assert total == 3
        assert has_more is False
        assert len(page) == 3


class TestCapacityEviction:
    def test_oldest_entries_drop_when_full(self) -> None:
        logger = CoAPTrafficLogger(maxlen=3)
        for i in range(5):
            logger.log_request(
                uri=f"u{i}",
                func_name="get",
                args=[],
                args_size=i,
            )
        page, total, _ = logger.get_entries(order="asc")
        assert total == 3
        assert [e["uri"] for e in page] == ["u2", "u3", "u4"]


class TestEnabledFlag:
    def test_enabled_class_attribute_default_true(self) -> None:
        # Decorators do `getattr(logger, "enabled", False)` — preserve default.
        assert CoAPTrafficLogger.enabled is True
        logger = CoAPTrafficLogger(maxlen=1)
        assert logger.enabled is True
