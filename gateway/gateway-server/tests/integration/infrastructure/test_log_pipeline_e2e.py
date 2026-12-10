# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Lua severity parser compatibility check.

The cloud forwarder runs ``parse_severity.lua`` to extract the level from each
log line; Pattern 1 expects ``YYYY-MM-DD HH:MM:SS[,mmm] LEVEL ...``. This test
verifies that every pillar's output line still matches Pattern 1 after the
hybrid formatter installs ``JsonPayloadFormatter``.

Safety net for "did we break Fluent Bit's pipeline?" without needing a live
Fluent Bit.
"""

from __future__ import annotations

import json
import logging
import re

import pytest

from src.infrastructure.logging.json_formatter import JsonPayloadFormatter

pytestmark = pytest.mark.integration

# Lua parse_severity.lua Pattern 1, ported to Python.
LUA_PATTERN_1 = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}[,\d]* (\w+)")

LEVEL_TO_PRIORITY = {
    "EMERGENCY": 0,
    "EMERG": 0,
    "ALERT": 1,
    "CRITICAL": 2,
    "CRIT": 2,
    "ERROR": 3,
    "ERR": 3,
    "WARNING": 4,
    "WARN": 4,
    "NOTICE": 5,
    "INFO": 6,
    "INF": 6,
    "DEBUG": 7,
    "DBG": 7,
}

FORMAT = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"


def _format_record(level: int, name: str, msg) -> str:  # type: ignore[no-untyped-def]
    record = logging.LogRecord(
        name=name,
        level=level,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=(),
        exc_info=None,
    )
    return JsonPayloadFormatter(FORMAT).format(record)


def _parse_priority(line: str) -> int:
    match = LUA_PATTERN_1.match(line)
    assert match is not None, f"Pattern 1 did not match: {line!r}"
    return LEVEL_TO_PRIORITY[match.group(1).upper()]


def test_plaintext_log_parses_correctly() -> None:
    line = _format_record(logging.INFO, "src.app", "Plain message")
    assert _parse_priority(line) == 6


@pytest.mark.parametrize(
    ("level", "name", "expected_priority"),
    [
        (logging.INFO, "audit.command_issued", 6),
        (logging.INFO, "audit.node_decommissioned", 6),
        (logging.INFO, "event.property_synced", 6),
        (logging.WARNING, "error.property_error", 4),
        (logging.ERROR, "error.coap_timeout", 3),
        (logging.INFO, "telemetry.mesh_stats", 6),
        (logging.INFO, "telemetry.sync_stats", 6),
        (logging.INFO, "telemetry.memory", 6),
    ],
)
def test_structured_log_parses_correctly(level: int, name: str, expected_priority: int) -> None:
    """Every pillar's JSON envelope line must match Pattern 1 and carry the
    correct severity through the parser."""
    line = _format_record(level, name, {"k": "v", "n": 42})
    assert _parse_priority(line) == expected_priority
    assert f"[{name}]" in line
    # The JSON portion follows ``] `` and must be parseable.
    json_part = line.split("] ", 1)[1]
    assert json.loads(json_part) == {"k": "v", "n": 42}
