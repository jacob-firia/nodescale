# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for JsonPayloadFormatter: dict-typed log messages are JSON-serialized
through the existing %(asctime)s %(levelname)-8s [%(name)s] %(message)s template;
string-typed messages behave identically to logging.Formatter."""

import logging
import re
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from src.infrastructure.logging.json_formatter import JsonPayloadFormatter

pytestmark = pytest.mark.unit

FORMAT = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"

# Lua parse_severity.lua Pattern 1, ported to Python.
LUA_PATTERN_1 = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,\d]* (\w+)")


def _make_record(msg, args=(), name="audit.command_issued", level=logging.INFO):
    return logging.LogRecord(
        name=name,
        level=level,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=args,
        exc_info=None,
    )


def test_dict_msg_is_serialized_to_json():
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record({"request_id": "cmd:abc", "actor": "alice@example.com"})
    output = fmt.format(record)
    # Find the JSON portion after the standard prefix.
    assert '{"request_id":"cmd:abc","actor":"alice@example.com"}' in output


def test_string_msg_is_unchanged():
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record("Started %s", args=("node_proxy",))
    output = fmt.format(record)
    assert "Started node_proxy" in output


def test_dict_with_datetime_uses_str_fallback():
    fmt = JsonPayloadFormatter(FORMAT)
    ts = datetime(2026, 5, 17, 14, 30, 1, tzinfo=UTC)
    record = _make_record({"first_seen": ts})
    output = fmt.format(record)
    assert "2026-05-17 14:30:01" in output


def test_dict_with_bytes_uses_str_fallback():
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record({"payload": b"\x01\x02"})
    output = fmt.format(record)
    # default=str on bytes renders as e.g. b'\x01\x02'; the point is it does not raise.
    assert "payload" in output


def test_dict_with_decimal_uses_str_fallback():
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record({"battery": Decimal("87.5")})
    output = fmt.format(record)
    assert "87.5" in output


def test_record_is_not_mutated_after_format():
    """If the same record is formatted twice (multi-handler setup), the second
    pass must see the original dict, not the previous JSON string."""
    fmt = JsonPayloadFormatter(FORMAT)
    payload = {"k": "v"}
    record = _make_record(payload)
    first = fmt.format(record)
    second = fmt.format(record)
    assert first == second
    assert record.msg is payload  # original dict preserved


def test_output_matches_lua_severity_parser_pattern_1():
    """The structured line must still match Pattern 1 in parse_severity.lua so
    the Fluent Bit pipeline correctly extracts the severity."""
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record({"k": "v"}, level=logging.WARNING)
    output = fmt.format(record)
    m = LUA_PATTERN_1.match(output)
    assert m is not None, f"Lua Pattern 1 did not match: {output!r}"
    assert m.group(1) == "WARNING"


def test_dict_msg_ignores_args():
    """Dict messages don't use %-formatting. Args, if present, are dropped."""
    fmt = JsonPayloadFormatter(FORMAT)
    record = _make_record({"k": "v"}, args=("ignored",))
    output = fmt.format(record)
    assert '{"k":"v"}' in output
    assert "ignored" not in output


class TestApiKeyRedaction:
    """No line carries an API key, which some providers take as the ``apikey`` query parameter."""

    KEY = "not-a-real-apikey"

    def test_httpx_request_line_is_redacted(self) -> None:
        record = _make_record(
            'HTTP Request: %s %s "%s %d %s"',
            args=(
                "GET",
                f"https://api.example.com/readings/v1/123?apikey={self.KEY}&details=true",
                "HTTP/1.1",
                403,
                "Forbidden",
            ),
            name="httpx",
        )
        out = JsonPayloadFormatter(FORMAT).format(record)
        assert self.KEY not in out
        assert "apikey=[REDACTED]&details=true" in out

    def test_a_traceback_quoting_the_url_is_redacted(self) -> None:
        error = RuntimeError(f"Client error for url 'https://x/v1?APIKEY={self.KEY}'")
        record = _make_record("Provider unexpected error", name="provider")
        record.exc_info = (RuntimeError, error, None)
        out = JsonPayloadFormatter(FORMAT).format(record)
        assert self.KEY not in out
        assert "APIKEY=[REDACTED]'" in out

    def test_a_dict_payload_is_redacted(self) -> None:
        out = JsonPayloadFormatter(FORMAT).format(_make_record({"params": {"apikey": self.KEY, "details": "true"}}))
        assert self.KEY not in out
        assert '"apikey":"[REDACTED]"' in out

    def test_a_line_without_a_key_is_unchanged(self) -> None:
        record = _make_record("polled %d nodes; monkey=%s", args=(4, "ok"))
        assert JsonPayloadFormatter(FORMAT).format(record).endswith("polled 4 nodes; monkey=ok")
