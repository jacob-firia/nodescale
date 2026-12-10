# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``MeshService.poll_node_and_wait(targets=...)`` — the immediate, targeted read.

The gateway has had both halves for a while: an immediate read that is always
the whole node (``full_get=True``) and a targeted read that is never
immediate (``enqueue_force_read`` → the expedited loop). The composition is
"poll this node now, carrying these": the service hands the targets to
``poll_node`` as an argument, and ``poll_node`` joins them to the node's queued
reads under the node lock. They ride this request — not a sweep or expedited
poll for the same node that happened to be waiting on the lock first (that
race is pinned at the gateway in ``test_poll_node_targets_under_lock.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from src.mesh.service import MeshService

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"


class _Node:
    mac = MAC


_ANSWERED: dict[str, Any] = {}


class _Gateway:
    def __init__(self, *, answer: Any = _ANSWERED) -> None:
        self.polls: list[dict[str, Any]] = []
        self._answer = answer

    async def poll_node(self, node: Any, *, full_get: bool = False, targets: Any = None) -> Any:
        self.polls.append({"full_get": full_get, "targets": targets})
        return self._answer


def _service(*, gateway: _Gateway) -> MeshService:
    service = MeshService.__new__(MeshService)
    service._gateway = gateway  # type: ignore[assignment]
    service.get_node = lambda _device_id: _Node()  # type: ignore[method-assign]
    return service


async def test_the_targets_are_an_argument_of_the_poll_that_is_sent_now() -> None:
    gateway = _Gateway()
    service = _service(gateway=gateway)

    answered = await service.poll_node_and_wait(MAC, targets={"envsns": ["air_temp", "humidity"]})

    assert answered is True
    # A targeted read is a plain get, not an fget, and the targets go with it
    # rather than through any state another poller could reach first.
    assert gateway.polls == [{"full_get": False, "targets": {"envsns": ["air_temp", "humidity"]}}]


async def test_no_targets_is_the_read_it_always_was() -> None:
    gateway = _Gateway()
    service = _service(gateway=gateway)

    await service.poll_node_and_wait(MAC, full_get=True)

    assert gateway.polls == [{"full_get": True, "targets": None}]


async def test_a_silent_device_is_still_false() -> None:
    service = _service(gateway=_Gateway(answer=None))
    assert await service.poll_node_and_wait(MAC, targets={"envsns": ["air_temp"]}) is False
