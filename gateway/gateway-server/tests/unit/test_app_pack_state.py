# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's ``state_inits`` run in the lifespan's optional phase, and their stops at shutdown.

``_init_pack_state`` calls each step with the app, in pack and list order, and
registers the stop it returns under the step's name; a step with nothing to
stop registers nothing, and one that raises is recorded as failed without
stopping the boot.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.app import _init_pack_state
from src.composition.contract import PackRegistration, StateInit
from src.infrastructure.tasks.service_registry import ServiceRegistry

pytestmark = pytest.mark.unit


def _app(*packs: PackRegistration) -> Any:
    return SimpleNamespace(state=SimpleNamespace(product_packs=list(packs)))


async def test_each_step_runs_with_the_app_and_its_stop_runs_at_shutdown() -> None:
    seen: list[Any] = []
    stopped: list[str] = []

    async def stop() -> None:
        stopped.append("a")

    def init_a(app: Any) -> Any:
        seen.append(app)
        return stop

    pack = PackRegistration(id="p", state_inits=(StateInit("a", init_a), StateInit("b", lambda _app: None)))
    app = _app(pack)
    services = ServiceRegistry()

    _init_pack_state(app, services)
    assert seen == [app]
    assert services.started == ["a"]

    await services.shutdown_all()
    assert stopped == ["a"]


def test_a_step_that_raises_is_failed_and_the_rest_still_run() -> None:
    def broken(_app: Any) -> Any:
        raise RuntimeError("no")

    async def stop() -> None:
        return None

    services = ServiceRegistry()
    _init_pack_state(
        _app(PackRegistration(id="p", state_inits=(StateInit("x", broken), StateInit("y", lambda _app: stop)))),
        services,
    )
    assert services.failed == ["x"]
    assert services.failure_reasons["x"] == "RuntimeError: no"
    assert services.started == ["y"]
