# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A traffic log entry always serializes, whatever raw bytes its RPC arguments or response hold."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from src.api.schemas.observability.observability_schemas import TrafficLogEntry, TrafficLogsResponse

pytestmark = pytest.mark.unit


def _entry(**extra: object) -> TrafficLogEntry:
    return TrafficLogEntry(ts=datetime(2026, 1, 1, tzinfo=UTC), type="request", uri="/rpc", **extra)


def test_raw_bytes_in_args_and_response_serialize_as_hex() -> None:
    # 0xff and 0xa1 are not UTF-8 on their own: serialized as text they would fail.
    entry = _entry(args=[b"\xff\x00", {"blob": bytearray(b"\xa1\x02")}], response={"payload": [b"\xc3"]})
    body = TrafficLogsResponse(logs=[entry], total_count=1, has_more=False).model_dump_json()
    assert '"ff00"' in body
    assert '"a102"' in body
    assert '"c3"' in body


def test_entries_without_bytes_are_unchanged() -> None:
    entry = _entry(args=[1, "x", {"k": [2.5, None]}], payloadSize=4)
    dumped = entry.model_dump()
    assert dumped["args"] == [1, "x", {"k": [2.5, None]}]
