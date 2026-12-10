# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Refuse an app in which two mounted routes answer the same method and path.

The router matches the first route, so a later one at the same method and path
could never answer. It imports nothing but the composition error, so an app
outside the gateway's composition (the mock fleet's own control plane) runs
the same check.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from src.composition.errors import PackConflictError

if TYPE_CHECKING:
    from collections.abc import Iterable

    from starlette.routing import BaseRoute


def check_routes(routes: Iterable[BaseRoute]) -> None:
    """Raise ``PackConflictError`` when two mounted routes answer the same method and path.

    Run once every router is mounted and its path is final. The router
    matches the first route, so a later one at the same method and path could
    never answer.
    """
    owners: dict[tuple[str, str], list[str]] = defaultdict(list)
    for route in routes:
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None)
        if path is None or methods is None:
            continue
        name = getattr(route, "name", "") or path
        for method in sorted(methods):
            owners[(method, path)].append(name)
    clashes = [
        f"{method} {path} is mounted {len(names)} times ({', '.join(names)})"
        for (method, path), names in owners.items()
        if len(names) > 1
    ]
    if clashes:
        raise PackConflictError(clashes)
