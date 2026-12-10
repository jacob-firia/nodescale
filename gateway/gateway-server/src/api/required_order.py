# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""List each schema's required properties in sorted order in the API description.

Pydantic lists a model's required fields in the order the class declares them,
and a subclass's after its base's. So when a pack's response model extends a
core one, the fields the pack adds come last, and moving a field from the core
model into the pack's subclass would reorder the published ``required`` list,
and change the description, though no client could tell the difference: JSON
Schema gives ``required`` no order, and ``properties`` are already listed
sorted. Each schema's ``required`` list is sorted, so the description depends
only on which fields a schema requires, never on which class declares them.

Only a schema's own list of property names is sorted. A parameter's or a
request body's ``required`` flag, and a property that happens to be named
``required``, are left alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from fastapi import FastAPI


def sort_required(document: Any) -> Any:
    """Sort, in place, the ``required`` list of every schema in *document*; return it."""
    if isinstance(document, dict):
        required = document.get("required")
        if "properties" in document and isinstance(required, list) and all(isinstance(n, str) for n in required):
            document["required"] = sorted(required)
        for child in document.values():
            sort_required(child)
    elif isinstance(document, list):
        for child in document:
            sort_required(child)
    return document


def install(app: FastAPI) -> None:
    """Make *app* describe every schema's required properties in sorted order."""
    generate = app.openapi

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = sort_required(generate())
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]  # FastAPI's documented way to extend it
