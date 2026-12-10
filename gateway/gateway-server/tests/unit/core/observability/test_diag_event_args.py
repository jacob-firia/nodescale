# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The diagnostic event commands: the arguments ``device-events`` takes, and the ``buffer`` shape."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.observability.use_cases.diag_handlers import handle_buffer, handle_device_events_ring

pytestmark = pytest.mark.unit


class _Ring:
    """Records the filters a handler asks the ring for."""

    def __init__(self) -> None:
        self.asked: dict[str, Any] = {}

    def get_device_events(self, _mac: str, **kw: Any) -> list[Any]:
        self.asked = kw
        return []

    def get_recent(self, **_kw: Any) -> list[Any]:
        return []

    def get_stats(self) -> dict[str, Any]:
        return {"total_events": 3, "capacity": 10, "unique_devices": 1}


def test_device_events_filters_by_event_kind() -> None:
    ring = _Ring()
    handle_device_events_ring(ring, "aa:bb", ["--event-kind=command_issued"])
    assert {k.value for k in ring.asked["event_kinds"]} == {"command_issued"}


def test_device_events_takes_no_type_argument() -> None:
    ring = _Ring()
    handle_device_events_ring(ring, "aa:bb", ["--type=command_issued"])
    assert ring.asked["event_kinds"] is None


def test_the_buffer_counts_its_events_once() -> None:
    assert handle_buffer(_Ring()) == {"messages": [], "total_events": 3, "buffer_capacity": 10}
