# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MeshService.enqueue_force_read expedites the carrying poll.

A force-read (deadband-bypass read) must not wait for the next ~5s
scheduled poll: enqueuing it also requests an expedited poll so the targeted
read returns within one CoAP round-trip. This mirrors the post-write expedite
(`set_device_properties`). The test exercises the REAL `enqueue_force_read` and
the REAL `request_expedited_poll` delegation, so it asserts the MAC actually
reaches the gateway's expedited-poll entry point.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock

import pytest

from src.mesh.service import MeshService

pytestmark = pytest.mark.unit


def _service_with(queue: Any, gateway: Any) -> MeshService:
    """A MeshService with only the two attributes these methods touch.

    `__new__` bypasses the heavy real constructor; `enqueue_force_read` reads
    `on_demand_read_queue`, and `request_expedited_poll` reads `_gateway`.
    """
    svc = MeshService.__new__(MeshService)
    svc.on_demand_read_queue = queue
    svc._gateway = gateway
    return svc


def test_enqueue_force_read_requests_expedited_poll() -> None:
    gateway = Mock()
    queue = Mock()
    svc = _service_with(queue, gateway)

    result = svc.enqueue_force_read("fe80::1", {"envsns": ["air_temp"]})

    assert result is True
    queue.enqueue.assert_called_once_with("fe80::1", {"envsns": ["air_temp"]})
    # The point of the change: the same MAC is handed to the expedited-poll loop
    # so the forced read rides a millisecond-latency poll, not the next 5s tick.
    gateway.request_expedited_poll.assert_called_once_with("fe80::1")


def test_enqueue_force_read_no_queue_does_not_expedite() -> None:
    gateway = Mock()
    svc = _service_with(None, gateway)

    result = svc.enqueue_force_read("fe80::1", {"envsns": ["air_temp"]})

    assert result is False
    # No queue configured -> early return -> no expedited poll requested.
    gateway.request_expedited_poll.assert_not_called()
