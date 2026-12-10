# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic in-memory CRUD collection with projection-on-read.

Stores frozen raw records keyed by string. On every read, a pure projection
function transforms the raw record into an entity with derived fields.
Projections are never cached — reads are always fresh.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Generic, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

TRaw = TypeVar("TRaw")
TEntity = TypeVar("TEntity")


class EntityCollection(Generic[TRaw, TEntity]):
    """In-memory CRUD collection with projection-on-read.

    Args:
        project: Pure function that transforms a raw record into a projected
            entity. Called on every ``get()``, ``get_all()``, and ``query()``.
    """

    def __init__(self, project: Callable[[TRaw], TEntity]) -> None:
        self._data: dict[str, TRaw] = {}
        self._project = project

    def put(self, key: str, raw: TRaw) -> None:
        """Store a raw record. Replaces any existing record with the same key."""
        self._data[key] = raw

    def get(self, key: str) -> TEntity | None:
        """Return the projected entity for the key, or None if missing."""
        raw = self._data.get(key)
        if raw is None:
            return None
        return self._project(raw)

    def get_raw(self, key: str) -> TRaw | None:
        """Return the raw record without projection, or None if missing."""
        return self._data.get(key)

    def get_all(self) -> list[TEntity]:
        """Return all records as projected entities."""
        return [self._project(raw) for raw in self._data.values()]

    def delete(self, key: str) -> bool:
        """Remove a record by key. Returns True if it existed."""
        return self._data.pop(key, None) is not None

    def query(self, predicate: Callable[[TEntity], bool]) -> list[TEntity]:
        """Return all projected entities matching the predicate."""
        return [e for e in (self._project(raw) for raw in self._data.values()) if predicate(e)]

    def keys(self) -> list[str]:
        """Return all keys in insertion order."""
        return list(self._data.keys())

    def clear(self) -> None:
        """Remove all records."""
        self._data.clear()

    def __iter__(self) -> Iterator[str]:
        """Iterate over keys."""
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)
