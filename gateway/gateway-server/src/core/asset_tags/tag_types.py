# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The asset tag types a product's packs declare, and what each does.

An operator commissions a tag with a type, and the type says what the gateway
does when a commissioned tag is near a device: put the device in one of its
presets, or light its identify lamp. Which types exist, and what
each does, are a pack's: a pack declares them in
``PackRegistration.tag_types``, by the value the API carries, and acts on them
in its own ingestion handlers. The core keeps the catalog, serves it at
``GET /api/v1/asset-tags/types``, and parses a type through the
``AssetTagType`` vocabulary, which lists exactly the declared values. A product
whose packs declare none has no types, and no tag can be commissioned.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

__all__ = ["TAG_TYPES", "TagTypeAction", "TagTypes"]


@dataclass(frozen=True)
class TagTypeAction:
    """What one asset tag type is called, and what the gateway does for a tag of it.

    Every field has a default, as every field of the pack contract does, so a
    field added later breaks no pack.

    Attributes:
        display_name: The type's name on screen; the value when empty.
        description: One line on what a tag of the type does.
        preset: The preset a device near the tag is put in, in the pack's own
            numbering, or None when the type sets none.
        lights_lamp: Whether a tag of the type lights the identify lamp of the
            device nearest it.
    """

    display_name: str = ""
    description: str = ""
    preset: int | None = None
    lights_lamp: bool = False


class TagTypes:
    """The declared types, by value, in the order the packs declare them."""

    def __init__(self) -> None:
        self._by_type: Mapping[str, TagTypeAction] = MappingProxyType({})
        self._lock = threading.Lock()

    def install(self, types: Iterable[tuple[str, TagTypeAction]]) -> None:
        """Make these ``(value, action)`` pairs the types, replacing any installed before.

        Raises ``ValueError`` naming each value declared twice, and then leaves
        the installed types as they were.
        """
        by_type: dict[str, TagTypeAction] = {}
        twice: list[str] = []
        for value, action in types:
            if value in by_type:
                twice.append(value)
            by_type[value] = action
        if twice:
            raise ValueError(f"more than one action for asset tag type(s) {sorted(set(twice))}")
        with self._lock:
            self._by_type = MappingProxyType(by_type)

    def reset(self) -> None:
        with self._lock:
            self._by_type = MappingProxyType({})

    def all(self) -> Mapping[str, TagTypeAction]:
        """Every declared type's action, by value, in declaration order."""
        with self._lock:
            return self._by_type

    def action(self, value: str) -> TagTypeAction | None:
        """The action of the type *value*, or None when no composed pack declares it."""
        return self.all().get(value)


#: The types of the product the process composed.
TAG_TYPES = TagTypes()
