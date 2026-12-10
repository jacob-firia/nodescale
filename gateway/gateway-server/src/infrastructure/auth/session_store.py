# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""In-memory session storage."""

import secrets
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Optional

from src.core.shared.clock import now


class SessionStore:
    """In-memory session storage."""

    def __init__(self) -> None:
        """Initialize SessionStore."""
        self.sessions: dict[str, dict[str, Any]] = {}

    def create_session(
        self, user_data: dict[str, Any], ttl_hours: int = 24, *, expires_at: Optional[datetime] = None
    ) -> str:
        """Create a new session.

        Args:
            user_data: User data to store in session
            ttl_hours: Session time-to-live in hours
            expires_at: An exact end instead, for a session that must not outlive what it came from

        Returns:
            Session ID
        """
        session_id = secrets.token_urlsafe(32)
        until = expires_at if expires_at is not None else now() + timedelta(hours=ttl_hours)
        self.sessions[session_id] = {"user": user_data, "expires_at": until}
        return session_id

    def find_session(self, matches: Callable[[dict[str, Any]], bool]) -> Optional[str]:
        """The id of a live session whose user *matches*, or ``None``."""
        current_time = now()
        for session_id, data in self.sessions.items():
            if data["expires_at"] > current_time and matches(data["user"]):
                return session_id
        return None

    def delete_sessions(self, matches: Callable[[dict[str, Any]], bool], *, keep: Optional[str] = None) -> int:
        """End every session whose user *matches*, except the session *keep*; how many ended."""
        ended = [
            session_id for session_id, data in self.sessions.items() if session_id != keep and matches(data["user"])
        ]
        for session_id in ended:
            del self.sessions[session_id]
        return len(ended)

    def get_session(self, session_id: str) -> Optional[dict[str, Any]]:
        """Get session data.

        Args:
            session_id: Session ID to retrieve

        Returns:
            Session data or None if not found or expired
        """
        if not session_id:
            return None

        session = self.sessions.get(session_id)
        if not session:
            return None

        if session["expires_at"] <= now():
            self.delete_session(session_id)
            return None

        return session

    def delete_session(self, session_id: str) -> None:
        """Delete a session.

        Args:
            session_id: Session ID to delete
        """
        self.sessions.pop(session_id, None)

    def cleanup_expired(self) -> int:
        """Remove all expired sessions from store.

        Returns:
            Number of sessions removed
        """
        current_time = now()
        expired = [sid for sid, data in self.sessions.items() if data["expires_at"] <= current_time]

        for sid in expired:
            del self.sessions[sid]

        return len(expired)

    def end_all(self) -> int:
        """End every session, as owner recovery does; returns how many there were."""
        count = len(self.sessions)
        self.sessions.clear()
        return count
