# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The descriptions a pack gives the core's response schemas in its product's API document.

The core describes its schemas and their fields in words that hold for any
device. Where a product's hardware says more (the range of its battery's
voltage, what its indicator's colours mean), its pack words the schema or field
for that product (``PackRegistration.schema_descriptions``): only the served
document's text changes, never a schema's shape or a response.

A key names a component schema of the served OpenAPI document (``PowerStatus``)
for the schema's own description, or the schema and one of its properties as
served (``PowerStatus.chgStat``) for the property's. The document is worded
when it is built (``src.api.openapi_descriptions``); a key that names no schema
or property there is refused then, so a renamed field cannot keep a stale word.
Two packs wording one key stop startup.

Pure module: no imports beyond the standard library.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from types import MappingProxyType

__all__ = ["SCHEMA_DESCRIPTIONS", "SchemaDescriptions", "split_key"]


def split_key(key: str) -> tuple[str, str | None]:
    """``"Schema"`` -> ``("Schema", None)``; ``"Schema.property"`` -> ``("Schema", "property")``."""
    schema, _, prop = key.partition(".")
    if not schema or (prop == "" and key.endswith(".")):
        raise ValueError(f"schema description key {key!r} names no schema or property")
    return schema, prop or None


class SchemaDescriptions:
    """The descriptions the composed packs give, installed once per composed app."""

    def __init__(self) -> None:
        self._descriptions: Mapping[str, str] = MappingProxyType({})

    def install(self, descriptions: Iterable[tuple[str, str]]) -> None:
        """Make these the packs' descriptions, replacing any installed before.

        Raises ``ValueError`` naming each key two packs word or that names no
        schema, and then leaves the installed descriptions as they were.
        """
        found: dict[str, str] = {}
        twice: list[str] = []
        for key, text in descriptions:
            split_key(key)
            if key in found:
                twice.append(key)
            found[key] = text
        if twice:
            raise ValueError(f"more than one pack describes {sorted(set(twice))}")
        self._descriptions = MappingProxyType(found)

    def reset(self) -> None:
        self.install(())

    def items(self) -> Iterable[tuple[str, str]]:
        """Each installed key and its description."""
        return self._descriptions.items()


#: The descriptions of the product the process composed.
SCHEMA_DESCRIPTIONS = SchemaDescriptions()
