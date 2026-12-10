# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The update check waits on the updater sidecar off the event loop.

It is an HTTP call with a 10 s timeout. While it waits, every other coroutine
(the mesh poll loop, the advertisement, other requests) keeps the loop.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

import pytest

from src.api.routers.system_routes import get_updates

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

pytestmark = pytest.mark.unit

CALL_SECONDS = 0.5
LOOP_BUDGET_SECONDS = 0.02


def _slow(answer: Any, started: threading.Event) -> Callable[[], Any]:
    def call() -> Any:
        started.set()
        time.sleep(CALL_SECONDS)
        return answer

    return call


async def _loop_stays_free(route: Coroutine[Any, Any, Any], started: threading.Event) -> Any:
    """Run ``route``; once its sidecar call is under way, another coroutine must get the loop at once."""
    task = asyncio.create_task(route)
    while not started.is_set():
        await asyncio.sleep(0.001)
    before = time.monotonic()
    await asyncio.sleep(0)
    assert time.monotonic() - before < LOOP_BUDGET_SECONDS
    assert not task.done(), "the sidecar call ran to the end before another coroutine got the loop"
    return await task


async def test_the_update_check_waits_for_the_tags_off_the_loop() -> None:
    started = threading.Event()
    registry = MagicMock(**{"list_tags.side_effect": _slow(["v1.0.0"], started)})
    response = await _loop_stays_free(get_updates(registry=registry), started)
    assert response.data is not None
    assert response.data.current_version is not None
    registry.list_tags.assert_called_once()
