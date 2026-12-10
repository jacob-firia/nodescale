# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""FastAPI dependency for ViewModelCache resolution."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request  # noqa: TC002

if TYPE_CHECKING:
    from src.core.devices.aggregate.view_model_cache import ViewModelCache


async def get_view_model_cache(request: Request) -> ViewModelCache | None:
    """Resolve the gateway's ViewModelCache singleton from app.state.

    Returns None when the cache is not wired — this is a deliberate
    affordance for integration tests that boot minimal FastAPI apps
    without the full composition root. Production startup always
    wires the cache via ``_init_view_model_cache`` in ``app.py``.

    **Calling contract — MUST follow:**

    All consuming routes MUST guard reads with both conditions:

        cache = Depends(get_view_model_cache)
        settings_service = Depends(get_gateway_settings_service)
        ...
        if cache is not None and settings_service.get_view_model_cache_enabled():
            # Cache path
            return envelope(cache.all_node_vms())
        # Fallback path (inline build)
        ...

    A route that forgets the ``cache is not None`` guard fails silently in
    production. The fallback path must always exist alongside the cache
    path until the cache becomes mandatory.
    """
    return getattr(request.app.state, "view_model_cache", None)
