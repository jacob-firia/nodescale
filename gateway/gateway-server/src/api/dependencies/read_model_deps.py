# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependencies for the maintained read models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Request  # noqa: TC002

if TYPE_CHECKING:
    from collections.abc import Callable


async def get_device_summary_service(request: Request) -> Any | None:
    """The maintained per-device summary read model, or None.

    None is a supported answer, not a failure: integration tests boot minimal
    apps without the composition root, and startup returns None if the models
    could not be built. Every consuming route must keep its inline build path
    behind a ``is not None`` guard, so a gateway without the models serves
    correct, slow answers rather than errors.
    """
    return getattr(request.app.state, "device_summary_service", None)


async def get_fleet_aggregate_service(request: Request) -> Any | None:
    """The memoized fleet-aggregate read model, or None. Same contract as above."""
    return getattr(request.app.state, "fleet_aggregate_service", None)


async def get_summary_invalidator(request: Request) -> Callable[[str], None] | None:
    """A callable that marks one device's cached summary stale, or None.

    Write routes pass this into ``set_device_properties`` so a saved value is
    visible on the very next read. Without it the cached row survives until the
    device's next poll or the read model's staleness sweep — up to 30 seconds
    during which the list still reports the pre-write value, which reads to an
    operator as the write having been rejected.

    Returns ``None`` when the read model is not running, which is a supported
    state: that gateway rebuilds each row per request and was never stale.
    """
    service = await get_device_summary_service(request)
    if service is None:
        return None
    return service.mark_dirty


async def get_setup_incomplete_fn(request: Request) -> Callable[[str], bool] | None:
    """``(node_id) -> bool``, whether that node's commissioning checklist is incomplete, or None.

    Built at startup only for a product whose packs turn on the setup status
    option (``setup_status.make_setup_incomplete_fn``); None everywhere else,
    and each status a route derives is then the one it derived before.
    """
    return getattr(request.app.state, "setup_incomplete", None)
