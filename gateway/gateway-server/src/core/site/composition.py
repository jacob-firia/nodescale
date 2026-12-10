# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Composition factory for the site bounded context.

The site context aggregates already-computed read-only views from other
contexts (devices, gateway) into the operator home-page view model. It has no
driven adapters of its own and therefore no ports — its inputs are simply
functions and services passed at use-case call time. The factory exposes the use
cases as a registry the composition root in app.py can consume.

The ``get_site_view_model`` here is the **core (product-neutral)** builder — it
returns a ``CoreSiteViewModel`` (generic asset rollup). ``/api/v1/site`` serves a
*shared* schema composed per product: the composition root uses the first
pack's site-rollup ``build_view_model`` (a pack's builder returns its own full
site view model) and falls back to this core builder for a product with no such pack.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.site.use_cases.queries.get_site_view_model import get_site_view_model

if TYPE_CHECKING:
    from collections.abc import Callable


def build_site() -> dict[str, Callable]:
    """Return the site context's wired use cases.

    Matches the convention of the build_alarms / build_firmware factories in
    sibling contexts. Site has no internal state and no ports,
    so the factory is a thin registry; this exists for symmetry and to
    centralize the import surface for the composition root.
    """
    return {
        "get_site_view_model": get_site_view_model,
    }
