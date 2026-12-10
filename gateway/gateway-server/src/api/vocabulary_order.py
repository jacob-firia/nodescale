# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Describe each open vocabulary with the values the product has, in sorted order.

A vocabulary is open when a pack, and not only the core, adds values to it:
the kinds of command and event, the subsystems that issue them, the types of
alarm (``src.core.shared.vocabularies``). FastAPI lists only an enum's members,
so the description adds the values the composed packs registered
(``PackRegistration.vocabularies``): an enum in a published description is a
promise that a client may see each value, and a product lists exactly the
values it can send, no pack value its packs do not add.

FastAPI also lists the values in the order the class defines them, so a value
a pack adds would land wherever its declaration happens to put it, and the
description, and the clients generated from it, would change with the order
the product composes its packs in. Each vocabulary is listed sorted, so the
list depends only on which values the product has. The asset tag types are
listed the same way: the core has none of its own, and each one is a value a
pack declares (``PackRegistration.tag_types``). A product whose packs
declare none describes it as a plain string, with no ``enum``: an empty one
would admit no string, and a client generated from it would have a type no
value has.

Only the description changes. The enums, the values the gateway parses and
serves, and everything it stores are the same: each value travels and is kept
as its string, never by its position.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.core.asset_tags.constants import AssetTagType
from src.core.devices.enums import AlarmType
from src.core.observability.use_cases.event_kind import CommandKind, EventKind
from src.core.observability.use_cases.source_taxonomy import SourceSubsystem

if TYPE_CHECKING:
    from collections.abc import Mapping

    from fastapi import FastAPI

SORTED_VOCABULARIES: tuple[str, ...] = tuple(
    vocabulary.__name__ for vocabulary in (AlarmType, AssetTagType, CommandKind, EventKind, SourceSubsystem)
)
"""The vocabularies the description lists sorted: the open ones and the asset tag types."""


def describe_vocabularies(description: dict[str, Any], composed: Mapping[str, tuple[str, ...]]) -> dict[str, Any]:
    """Add *composed*'s values to each vocabulary *description* lists, then sort each, in place."""
    schemas = description.get("components", {}).get("schemas", {})
    for name in SORTED_VOCABULARIES:
        schema = schemas.get(name)
        # A vocabulary with no members is described with no enum (``OpenVocabulary``).
        if schema is None or ("enum" not in schema and schema.get("type") != "string"):
            continue
        listed = list(schema.get("enum", ()))
        listed += [value for value in composed.get(name, ()) if value not in listed]
        if listed:
            schema["enum"] = sorted(listed)
    return description


def install(app: FastAPI, composed: Mapping[str, tuple[str, ...]]) -> None:
    """Make *app* describe each vocabulary with *composed*'s values added, sorted."""
    generate = app.openapi
    # Kept from now: the description is built on first request, by when another
    # composition in this process may have registered other values.
    served = {name: tuple(values) for name, values in composed.items()}

    def openapi() -> dict[str, Any]:
        if app.openapi_schema is None:
            app.openapi_schema = describe_vocabularies(generate(), served)
        return app.openapi_schema

    app.openapi = openapi  # type: ignore[method-assign]  # FastAPI's documented way to extend it
