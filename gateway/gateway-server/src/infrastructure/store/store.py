# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Generic in-memory CRUD store.

The Store is a dict-of-dicts keyed by record type (class) and record key (string).
Record types must be registered before use. Persistent record types trigger a
callback on put/delete so a write-behind layer can flush to DB. Observers can
subscribe per record type to receive write notifications independently from the
persistence callback (e.g. event logging, expedited polls).

Concurrency: runs in a single-threaded asyncio event loop. All operations are
synchronous dict operations — no locking needed. DB flushes happen via the
persistence callback (which should use run_in_executor internally).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)


class Store:
    """Generic in-memory CRUD store keyed by (record_type, key)."""

    def __init__(self) -> None:
        self._registrations: dict[type, bool] = {}
        self._data: dict[type, dict[str, Any]] = {}
        self._persistence_callback: Callable[[type, str, Any], None] | None = None
        self._observers: dict[type, list[Callable[[str, Any, str | None], None]]] = {}

    def register(self, record_type: type, *, persistent: bool = False) -> None:
        """Register a record type. Must be called before get/put/delete/query."""
        if record_type in self._registrations:
            raise ValueError(f"{record_type.__name__} already registered")
        self._registrations[record_type] = persistent
        self._data[record_type] = {}
        self._observers[record_type] = []

    def set_persistence_callback(self, callback: Callable[[type, str, Any], None]) -> None:
        """Set the callback invoked on put/delete for persistent record types.

        The callback receives (record_type, key, record) where record is None
        on delete.
        """
        self._persistence_callback = callback

    def register_observer(
        self,
        record_type: type,
        observer: Callable[[str, Any, str | None], None],
    ) -> None:
        """Register an observer for writes to a specific record type.

        Observers receive (key, record, source) on put (record is the new value)
        and (key, None, source) on delete. No-op deletes (key not present)
        do not fire observers. Observers fire after the persistence callback.
        Exceptions in one observer are logged and do not block other
        observers or the write itself.
        """
        self._check_registered(record_type)
        self._observers[record_type].append(observer)

    def is_registered(self, record_type: type) -> bool:
        """Whether this Store holds the given record type at all.

        For readers that can answer usefully without a type — "the sync table
        says nothing about this node" is a real answer — as opposed to
        writers, for which an unregistered type is always a bug and ``put``
        should keep raising.
        """
        return record_type in self._registrations

    def get(self, record_type: type, key: str) -> Any | None:
        """Return the record for the given type and key, or None if missing."""
        self._check_registered(record_type)
        return self._data[record_type].get(key)

    def get_all(self, record_type: type) -> list[Any]:
        """Return all records for the given type."""
        self._check_registered(record_type)
        return list(self._data[record_type].values())

    def put(
        self,
        record_type: type,
        key: str,
        record: Any,
        *,
        source: str | None = None,
    ) -> None:
        """Store a record. Replaces any existing record with the same key.

        ``source`` is forwarded to observers but not to the persistence callback.
        """
        self._check_registered(record_type)
        self._data[record_type][key] = record
        if self._registrations[record_type] and self._persistence_callback:
            self._persistence_callback(record_type, key, record)
        self._notify_observers(record_type, key, record, source)

    def hydrate(
        self,
        record_type: type,
        key: str,
        record: Any,
        *,
        source: str | None = None,
    ) -> None:
        """Load a record that came *from* the database, without writing it back.

        ``put`` fires the persistence callback, and every flush branch commits,
        so hydrating through ``put`` would rewrite each row with the values it
        had just read — one commit per record, before the gateway had served a
        single request. Harmless at a hundred node rows; not harmless once a
        record type holds thousands.

        Observers still fire: they are how the rest of the system learns a
        record exists, and hydration is exactly when they need to know.
        """
        self._check_registered(record_type)
        self._data[record_type][key] = record
        self._notify_observers(record_type, key, record, source)

    def delete(
        self,
        record_type: type,
        key: str,
        *,
        source: str | None = None,
    ) -> None:
        """Remove a record by key. No-op if key does not exist."""
        self._check_registered(record_type)
        existed = key in self._data[record_type]
        self._data[record_type].pop(key, None)
        if self._registrations[record_type] and self._persistence_callback:
            self._persistence_callback(record_type, key, None)
        if existed:
            self._notify_observers(record_type, key, None, source)

    def query(self, record_type: type, predicate: Callable[[Any], bool]) -> list[Any]:
        """Return all records of the given type matching the predicate."""
        self._check_registered(record_type)
        return [r for r in self._data[record_type].values() if predicate(r)]

    def _notify_observers(
        self,
        record_type: type,
        key: str,
        record: Any,
        source: str | None,
    ) -> None:
        for observer in self._observers.get(record_type, ()):
            try:
                observer(key, record, source)
            except Exception:
                log.exception(
                    "Store observer for %s raised on key=%s source=%s",
                    record_type.__name__,
                    key,
                    source,
                )

    def _check_registered(self, record_type: type) -> None:
        if record_type not in self._registrations:
            raise KeyError(f"{record_type.__name__} not registered in Store")
