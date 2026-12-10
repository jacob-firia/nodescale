# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the one gate every wsbrd operation passes.

Two operations on wsbrd at once -- a size change restarting it while an RCP
reset stops it -- leave the radio in a state neither expected. The gate never
queues: a second caller is refused at once and told what holds it.
"""

from __future__ import annotations

import pytest

from src.core.gateway.exceptions import WsbrdBusyError
from src.core.gateway.use_cases.services.wsbrd_gate import WsbrdGate

pytestmark = pytest.mark.unit


@pytest.mark.asyncio
async def test_a_free_gate_is_taken_and_names_its_holder() -> None:
    gate = WsbrdGate()
    assert gate.holder is None
    assert not gate.is_held()

    hold = await gate.acquire("a network size change")

    assert gate.is_held()
    assert gate.holder == "a network size change"
    hold.release()
    assert not gate.is_held()
    assert gate.holder is None


@pytest.mark.asyncio
async def test_a_second_caller_is_refused_and_told_who_holds_it() -> None:
    gate = WsbrdGate()
    await gate.acquire("a network size change")

    with pytest.raises(WsbrdBusyError) as caught:
        await gate.acquire("an RCP network reset")

    assert caught.value.holder == "a network size change"
    assert "a network size change" in str(caught.value)
    # The refused caller did not take or disturb the gate.
    assert gate.holder == "a network size change"


@pytest.mark.asyncio
async def test_release_is_idempotent_and_frees_the_gate_for_the_next_caller() -> None:
    gate = WsbrdGate()
    first = await gate.acquire("a mesh radio start")
    first.release()
    first.release()

    second = await gate.acquire("a mesh radio restart")
    # A stale hold released again must not free someone else's hold.
    first.release()
    assert gate.holder == "a mesh radio restart"
    second.release()
    assert not gate.is_held()


@pytest.mark.asyncio
async def test_hold_releases_when_the_body_raises() -> None:
    gate = WsbrdGate()
    seen: list[str | None] = []

    async def reset_that_fails() -> None:
        async with gate.hold("an RCP network reset"):
            seen.append(gate.holder)
            raise RuntimeError("docker unreachable")

    with pytest.raises(RuntimeError):
        await reset_that_fails()

    assert seen == ["an RCP network reset"]
    assert not gate.is_held()


@pytest.mark.asyncio
async def test_hold_refuses_while_another_operation_holds_the_gate() -> None:
    gate = WsbrdGate()
    await gate.acquire("a network rename")
    ran: list[bool] = []

    async def reset() -> None:
        async with gate.hold("an RCP network reset"):
            ran.append(True)

    with pytest.raises(WsbrdBusyError):
        await reset()

    assert ran == []
    assert gate.holder == "a network rename"
