# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The application's ``asyncio``: CPython's, with MicroPython's additions, on the node's loop.

Not one of the core's modules and not in the API stubs: MicroPython's own. ``run()`` starts the
application's main task on the node's loop and returns, so ``main.py`` finishes loading and the
test drives the clock; on the node it never returns.
"""


from asyncio import *  # noqa: F403
from asyncio import Event as _Event
from asyncio import sleep as _sleep

#: The node this copy belongs to: the loader sets it once the module has run.
_node = None


class ThreadSafeFlag:
    """MicroPython's flag: ``set()`` from a callback wakes one ``wait()``, which clears it."""

    def __init__(self):
        self._event = None

    def _ev(self):
        if self._event is None:
            self._event = _Event()
        return self._event

    def set(self):
        self._ev().set()

    def clear(self):
        self._ev().clear()

    async def wait(self):
        ev = self._ev()
        await ev.wait()
        ev.clear()


async def sleep_ms(ms):
    await _sleep(ms / 1000)


def get_event_loop():
    return _node.loop


def create_task(coro):
    return _node.loop.create_task(coro)


def run(coro):
    task = _node.loop.create_task(coro)
    _node.set_main_task(task)
    return task
