# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Word the served OpenAPI document with the packs' schema descriptions.

``apply_schema_descriptions(app)`` makes the app's document, each time it is
built, carry the descriptions the composed packs give the core's schemas
(``src.core.shared.schemas.schema_descriptions``). It changes only description
text: no schema, property or route.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.shared.schemas.schema_descriptions import SCHEMA_DESCRIPTIONS, split_key

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastapi import FastAPI

__all__ = ["apply_schema_descriptions", "word_schemas"]


def word_schemas(document: dict[str, Any], descriptions: Iterable[tuple[str, str]]) -> None:
    """Set each description on the document's component schema or property it names.

    Raises ``ValueError`` naming every key that names no component schema or
    no property of it, before changing anything.
    """
    schemas: dict[str, Any] = document.get("components", {}).get("schemas", {})
    targets: list[tuple[dict[str, Any], str]] = []
    missing: list[str] = []
    for key, text in descriptions:
        schema_name, prop = split_key(key)
        schema = schemas.get(schema_name)
        if schema is None:
            missing.append(key)
            continue
        if prop is None:
            targets.append((schema, text))
            continue
        target = schema.get("properties", {}).get(prop)
        if target is None:
            missing.append(key)
            continue
        targets.append((target, text))
    if missing:
        raise ValueError(f"schema descriptions name no schema or property in this document: {sorted(missing)}")
    for target, text in targets:
        target["description"] = text


def apply_schema_descriptions(app: FastAPI) -> None:
    """Make ``app.openapi()`` word the document it builds with the packs' descriptions.

    Call once, after every router is mounted. The document is built and worded
    on its first request and kept, as FastAPI keeps it.
    """
    build = app.openapi

    def openapi() -> dict[str, Any]:
        if not app.openapi_schema:
            document = build()
            try:
                word_schemas(document, SCHEMA_DESCRIPTIONS.items())
            except ValueError:
                # Never keep an unworded document: the next request words it again and fails the same way.
                app.openapi_schema = None
                raise
        return app.openapi_schema  # type: ignore[return-value]

    app.openapi = openapi  # type: ignore[method-assign]
