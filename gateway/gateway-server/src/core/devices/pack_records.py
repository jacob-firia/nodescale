# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The record types a pack keeps in the Store, each with how it is stored.

The Store holds the core's records (``src.core.devices.records``) and the
ones the composed packs declare (``PackRegistration.store_records``). A pack
keeps its records in tables of its own, which the core never names, so each
declaration carries the two functions that read and write them: the core
registers the type with the Store, hydrates it at startup with ``load`` and
hands every later put and delete to ``save``, as it does its own types. A
record is then read and written through the Store like any other, and every
Store observer sees it change.

A record may live beside a node (``per_node``): keyed by the
node's id, it is deleted with the node, and it may fill fields of the
node's detail (``detail_fields``), which must be fields of the detail
model the product serves (``PackRegistration.response_models``).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

__all__ = ["PACK_STORE_RECORDS", "PackStoreRecord", "PackStoreRecords"]


@dataclass(frozen=True)
class PackStoreRecord:
    """One record type a pack keeps in the Store.

    Attributes:
        record_type: the record class, the Store's key for the type.
        load: every stored record, as ``(key, record)`` pairs, read with the
            database session it is given. Called once, at startup.
        save: write one record with the session it is given, or delete the
            stored one when the record is None, and commit. Called on every
            put and delete of the type; one that raises fails the write.
        per_node: the record is keyed by a node's id and is deleted
            when the node's ``NodeConfig`` is.
        detail_fields: for a ``per_node`` record, the fields it fills on
            its node's detail, given the record, or None when the
            node has none.
    """

    record_type: type
    load: Callable[[Any], Iterable[tuple[str, Any]]]
    save: Callable[[Any, str, Any], None]
    per_node: bool = False
    detail_fields: Callable[[Any], Mapping[str, Any]] | None = None


class PackStoreRecords:
    """The installed declarations, in pack order."""

    def __init__(self) -> None:
        self._records: tuple[PackStoreRecord, ...] = ()
        self._lock = threading.Lock()

    def install(self, records: Iterable[PackStoreRecord], *, core_types: Iterable[type] = ()) -> None:
        """Make these the declarations, replacing any installed before.

        Raises ``ValueError`` naming each record type declared twice or
        already the core's, and then leaves the installed ones as they were:
        two writers of one type would each store it in their own tables.
        """
        records = tuple(records)
        seen = set(core_types)
        clashes: list[str] = []
        for record in records:
            if record.record_type in seen:
                clashes.append(record.record_type.__name__)
            seen.add(record.record_type)
        if clashes:
            raise ValueError(f"store record type(s) {sorted(set(clashes))} declared twice or already the core's")
        with self._lock:
            self._records = records

    def reset(self) -> None:
        """Remove every declaration, as a fresh process has none."""
        with self._lock:
            self._records = ()

    def all(self) -> tuple[PackStoreRecord, ...]:
        """Every installed declaration, in pack order."""
        with self._lock:
            return self._records

    def for_type(self, record_type: type) -> PackStoreRecord | None:
        """The declaration of a record type, or None when no pack declares it."""
        return next((record for record in self.all() if record.record_type is record_type), None)

    def register_with(self, store: Any, record_type: type) -> None:
        """Register every declared type with ``store`` as persistent.

        A ``per_node`` record follows its node: deleting the
        node's ``record_type`` record deletes the record of the same
        key, through the Store, so its table loses the row too.
        """
        for record in self.all():
            store.register(record.record_type, persistent=True)
            if record.per_node:
                store.register_observer(record_type, _deleted_with(store, record.record_type))

    def detail_fields(self, store: Any, node_id: str) -> dict[str, Any]:
        """The fields the node's ``per_node`` records fill on its detail."""
        fields: dict[str, Any] = {}
        for record in self.all():
            if record.per_node and record.detail_fields is not None and store.is_registered(record.record_type):
                fields.update(record.detail_fields(store.get(record.record_type, node_id)))
        return fields


def _deleted_with(store: Any, record_type: type) -> Callable[[str, Any, str | None], None]:
    def follow(node_id: str, node: Any, source: str | None) -> None:
        if node is None:
            store.delete(record_type, node_id, source=source)

    return follow


#: The declarations of the product the process composed.
PACK_STORE_RECORDS = PackStoreRecords()
