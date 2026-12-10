# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture Invariant: a cancellation must be able to leave a loop.

`task.cancel()` is a *request*. A coroutine that catches `CancelledError` and
carries on — or awaits something under `contextlib.suppress(CancelledError)` —
consumes that request, and whoever is awaiting the task waits forever on work
it already asked to stop. A background loop that does this cannot be shut down.

The codebase uses the cancel-then-await idiom in about fifteen `stop()`
functions, and there it is correct: the function is meant to end, so consuming
its own cancellation costs nothing. Copied into a loop body or a `finally`,
the same three lines become unstoppable, and no off-the-shelf linter catches it: ruff has no rule for it,
and flake8-async does not model `contextlib.suppress` at all.

So this test draws the line the idiom does not: **inside an `async def`, a
cancellation caught or suppressed within a loop body or a `finally` must let
control out** (`raise`, `return`, or `break`). Everywhere else the idiom is
left alone.

To clean up helper tasks in a `finally`, cancel them and then
`await asyncio.wait({...})` — it raises neither their cancellation nor the
enclosing coroutine's. Deliberate exceptions go in ``ALLOWED`` with a reason.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_SRC = Path(__file__).resolve().parents[3] / "src"

# Names whose capture swallows a cancellation. BaseException is included
# because CancelledError inherits from it, not from Exception.
_CANCEL_NAMES = frozenset({"CancelledError", "BaseException"})

# (module path relative to src/, line-substring) pairs exempted, each with a
# stated reason. Add deliberately — an entry here is a promise that the site
# cannot strand a caller.
ALLOWED: dict[str, tuple[str, ...]] = {}


def _names_a_cancellation(node: ast.AST) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in _CANCEL_NAMES:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in _CANCEL_NAMES:
            return True
    return False


def _control_leaves(body: list[ast.stmt]) -> bool:
    """True when the handler provably hands control back out of the loop."""
    for stmt in body:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda):
                continue  # a nested def's own raise/return says nothing here
            if isinstance(sub, ast.Raise | ast.Return | ast.Break):
                return True
    return False


def _suppresses_cancellation(node: ast.With | ast.AsyncWith) -> bool:
    for item in node.items:
        call = item.context_expr
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name == "suppress" and any(_names_a_cancellation(arg) for arg in call.args):
            return True
    return False


def _offence(node: ast.AST) -> str | None:
    if isinstance(node, ast.ExceptHandler):
        catches = node.type is None or _names_a_cancellation(node.type)
        if catches and not _control_leaves(node.body):
            return "catches a cancellation without letting control out"
    if isinstance(node, ast.With | ast.AsyncWith) and _suppresses_cancellation(node):
        return "suppresses a cancellation"
    return None


def scan_source(source: str) -> list[tuple[int, str, str, str]]:
    """Return (lineno, where, why, snippet) for each dangerous site in a module."""
    lines = source.splitlines()
    found: list[tuple[int, str, str, str]] = []

    def visit(node: ast.AST, *, in_async: bool, in_loop: bool, in_finally: bool) -> None:
        # A nested def resets the context: its own loops and finallys are what
        # matter to it, not the enclosing function's.
        if isinstance(node, ast.FunctionDef | ast.Lambda):
            for child in ast.iter_child_nodes(node):
                visit(child, in_async=False, in_loop=False, in_finally=False)
            return
        if isinstance(node, ast.AsyncFunctionDef):
            for child in ast.iter_child_nodes(node):
                visit(child, in_async=True, in_loop=False, in_finally=False)
            return

        if in_async and (in_loop or in_finally):
            why = _offence(node)
            if why is not None:
                where = "a loop body" if in_loop else "a finally block"
                found.append((node.lineno, where, why, lines[node.lineno - 1].strip()))

        if isinstance(node, ast.Try):
            for child in node.body + node.handlers + node.orelse:
                visit(child, in_async=in_async, in_loop=in_loop, in_finally=in_finally)
            for child in node.finalbody:
                visit(child, in_async=in_async, in_loop=in_loop, in_finally=True)
            return

        loop_now = in_loop or isinstance(node, ast.While | ast.For | ast.AsyncFor)
        for child in ast.iter_child_nodes(node):
            visit(child, in_async=in_async, in_loop=loop_now, in_finally=in_finally)

    visit(ast.parse(source), in_async=False, in_loop=False, in_finally=False)
    return sorted(set(found))


def test_no_cancellation_is_swallowed_inside_a_loop_or_finally() -> None:
    offenders: list[str] = []
    for path in sorted(REPO_SRC.rglob("*.py")):
        rel = path.relative_to(REPO_SRC).as_posix()
        try:
            source = path.read_text()
        except OSError:  # pragma: no cover - unreadable file
            continue
        for lineno, where, why, snippet in scan_source(source):
            if any(token in snippet for token in ALLOWED.get(rel, ())):
                continue
            offenders.append(f"{rel}:{lineno}: in {where}, {snippet}  ({why})")

    assert not offenders, (
        "A cancellation must be able to leave a loop. `task.cancel()` is only a "
        "request: a coroutine that consumes it keeps running, and whoever awaits "
        "that task waits forever.\n\n"
        "  - To reap helper tasks in a `finally`, cancel them and then "
        "`await asyncio.wait({...})` — it raises neither their cancellation nor "
        "this coroutine's.\n"
        "  - Keep `cancel(); with suppress(CancelledError): await task` to `stop()` "
        "functions, which are meant to end.\n"
        "  - If a handler must swallow, `raise` / `return` / `break` out of the loop, "
        "or re-raise when `asyncio.current_task().cancelling()` is non-zero.\n"
        "  - Give every loop a stop flag as well; cancellation is the last resort.\n\n"
        "Found at:\n  " + "\n  ".join(offenders)
    )


def test_the_scanner_catches_the_shape_it_exists_to_catch() -> None:
    """Guard the guard: a change that quietly stops detecting must fail here."""
    dangerous = (
        "import asyncio, contextlib\n"
        "async def loop():\n"
        "    while True:\n"
        "        t = asyncio.ensure_future(asyncio.sleep(1))\n"
        "        try:\n"
        "            await asyncio.wait({t})\n"
        "        finally:\n"
        "            t.cancel()\n"
        "            with contextlib.suppress(asyncio.CancelledError):\n"
        "                await t\n"
    )
    assert scan_source(dangerous), "the scanner missed a suppressed cancel in a finally"

    swallowing_handler = (
        "import asyncio\n"
        "async def loop():\n"
        "    while True:\n"
        "        try:\n"
        "            await asyncio.sleep(1)\n"
        "        except asyncio.CancelledError:\n"
        "            continue\n"
    )
    assert scan_source(swallowing_handler), "the scanner missed a swallowing except in a loop"

    # The safe house idiom: a stop() function with no loop and no finally.
    safe_stop = (
        "import asyncio, contextlib\n"
        "async def stop(task):\n"
        "    task.cancel()\n"
        "    with contextlib.suppress(asyncio.CancelledError):\n"
        "        await task\n"
    )
    assert not scan_source(safe_stop), "the scanner false-positives on the safe stop() idiom"

    # A loop handler that exits is fine — the cancellation does leave.
    exiting_handler = (
        "import asyncio\n"
        "async def loop():\n"
        "    while True:\n"
        "        try:\n"
        "            await asyncio.sleep(1)\n"
        "        except asyncio.CancelledError:\n"
        "            break\n"
    )
    assert not scan_source(exiting_handler), "the scanner false-positives on a handler that breaks"
