# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the diagnostic ``app.state`` factories.

Each factory is a thin ``_resolve_from_state`` call, so what is worth pinning
is not the resolution mechanics (``test_resolver.py`` owns those) but the two
things a typo would silently break:

1. **The attribute name.** A factory reading ``app.state.polltracer`` would
   raise a 503 that looks exactly like a degraded startup, on every request,
   forever. The name is the contract between the lifespan (``src/app.py``) and
   the routers.
2. **The 503-on-missing behavior.** These collaborators are genuinely nullable
   — the composition root leaves ``None`` behind on a degraded start — and a
   route that answered 200 with an empty payload would read as "nothing to
   report" rather than "this subsystem never came up".
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

import pytest
from fastapi import Request

if TYPE_CHECKING:
    from collections.abc import Callable

from src.api.dependencies import diag_deps
from src.api.dependencies.diag_deps import (
    get_alarms_diag_views,
    get_command_ring,
    get_error_store,
    get_firmware_provider,
    get_health_registry,
    get_poll_tracer,
    get_radios,
    get_rollout_coordinator,
    get_service_registry,
    get_vm_cache_diag_views,
)
from src.infrastructure.errors import ApiError

# (factory, the app.state attribute it must read). Kept as one table so a new
# factory without a test is visibly missing rather than quietly untested.
FACTORIES: list[tuple[Callable[[Request], Any], str]] = [
    (get_error_store, "error_store"),
    (get_health_registry, "health_registry"),
    (get_poll_tracer, "poll_tracer"),
    (get_vm_cache_diag_views, "vm_cache_diag_views"),
    (get_radios, "gateway_instance"),
    (get_service_registry, "service_registry"),
    (get_alarms_diag_views, "alarms_diag_views"),
    (get_rollout_coordinator, "rollout_coordinator"),
    (get_firmware_provider, "firmware_provider"),
    (get_command_ring, "command_ring"),
]


def test_every_factory_is_covered() -> None:
    """``FACTORIES`` lists every public factory in the module.

    Without this the table's "a new factory without a test is visibly missing"
    claim is a convention, and conventions do not fail builds. A factory added
    for a new command but left out of the table would otherwise ship with its
    attribute name — the contract with the lifespan — unpinned.
    """
    defined = {n for n in dir(diag_deps) if n.startswith("get_")}
    covered = {f.__name__ for f, _ in FACTORIES}
    assert defined == covered, f"untested factories: {sorted(defined - covered)}"


def _request(**state: Any) -> Request:
    """Build a Request whose ``app.state`` carries the given attributes."""
    return Request({"type": "http", "app": SimpleNamespace(state=SimpleNamespace(**state))})


@pytest.mark.parametrize(("factory", "attr"), FACTORIES, ids=[a for _, a in FACTORIES])
def test_factory_returns_the_state_singleton(factory: Callable[[Request], Any], attr: str) -> None:
    """Each factory returns exactly the object wired onto its ``app.state`` attribute."""
    sentinel = object()
    assert factory(_request(**{attr: sentinel})) is sentinel


@pytest.mark.parametrize(("factory", "attr"), FACTORIES, ids=[a for _, a in FACTORIES])
def test_factory_raises_503_when_unwired(factory: Callable[[Request], Any], attr: str) -> None:
    """A missing collaborator is a 503 naming the attribute, not an AttributeError.

    This is the degraded-startup path: ``_init_diagnostics`` returns
    ``None, None`` when diagnostics fail, and ``vm_cache_diag_views`` stays
    ``None`` when the view-model cache never built. The route has to say which
    piece is missing.
    """
    with pytest.raises(ApiError) as exc_info:
        factory(_request())
    assert exc_info.value.status == 503
    assert attr in (exc_info.value.detail or "")


@pytest.mark.parametrize(("factory", "attr"), FACTORIES, ids=[a for _, a in FACTORIES])
def test_factory_raises_503_when_explicitly_none(factory: Callable[[Request], Any], attr: str) -> None:
    """``None`` on ``app.state`` is treated the same as absent.

    The composition root *assigns* ``None`` rather than skipping the
    assignment, so present-but-None is the shape this actually takes in
    production, not the missing-attribute shape above.
    """
    with pytest.raises(ApiError) as exc_info:
        factory(_request(**{attr: None}))
    assert exc_info.value.status == 503


def test_every_attribute_read_is_actually_wired() -> None:
    """Each name a factory reads is assigned by the composition root (``src/app.py``).

    The two halves of this contract live in different files and neither
    references the other, so a typo on either side type-checks, imports, and
    passes every test above — the parametrized cases seed whatever name the
    factory asks for, so they agree with a misspelling rather than catching it.
    In production the same typo is a permanent 503 that looks exactly like a
    degraded subsystem.

    Read statically from source: booting the app to check would need the whole
    composition root and would still only prove the paths that particular boot
    happened to take.
    """
    import ast
    import inspect

    from src.api.dependencies import diag_deps as deps_module

    # Names passed as the second arg of _resolve_from_state(request, "<name>", T).
    reads: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(deps_module))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "_resolve_from_state"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
        ):
            reads.add(node.args[1].value)
    assert reads, "no _resolve_from_state calls found — did the factories change shape?"

    # Names assigned as `app.state.<name> = ...` anywhere in the composition root.
    import src.app as app_module

    writes: set[str] = set()
    for node in ast.walk(ast.parse(inspect.getsource(app_module))):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Attribute)
                and target.value.attr == "state"
                and isinstance(target.value.value, ast.Name)
                and target.value.value.id == "app"
            ):
                writes.add(target.attr)

    assert reads <= writes, f"read from app.state but never assigned: {sorted(reads - writes)}"
