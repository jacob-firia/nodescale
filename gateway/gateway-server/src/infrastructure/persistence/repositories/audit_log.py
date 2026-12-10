# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for AuditLogModel writes — single-purpose, short-lived sessions."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session


class AuditLogRepository:
    """Writes audit log entries to the AuditLogModel table.

    Holds a session_factory (not a long-lived session). Each write opens a new
    short-lived session, commits, and closes — no shared mutable session state.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory
        self._observers: list[Callable[..., None]] = []

    def add_observer(self, callback: Callable[..., None]) -> None:
        """Register a callback invoked after each successful write.

        The callback receives the same keyword arguments as ``write()``:
        ``action``, ``target``, ``user``, ``details``.  Exceptions raised by
        the callback are suppressed so observers never interrupt the write path.
        """
        self._observers.append(callback)

    def write(
        self,
        *,
        action: str,
        target: str,
        user: str,
        details: dict[str, Any],
        timestamp: datetime | None = None,
    ) -> None:
        """Write a single audit log entry, scoped to a short-lived session.

        Args:
            action: Action name (e.g. "decommission_node", "rename_node").
            target: Subject of the action (typically a node_id).
            user: User or system that initiated the action.
            details: Free-form dict capturing previous/new values, etc.
            timestamp: Optional explicit timestamp. Defaults to ``datetime.now(UTC)``.
        """
        from src.infrastructure.persistence.models.node_models import AuditLogModel

        ts = timestamp or datetime.now(UTC)
        session = self._session_factory()
        try:
            entry = AuditLogModel(
                timestamp=ts,
                user=user,
                action=action,
                target=target,
                details=details,
            )
            session.add(entry)
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

        for cb in self._observers:
            with contextlib.suppress(Exception):
                cb(action=action, target=target, user=user, details=details)
