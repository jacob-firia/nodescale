# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for GatewaySettingsModel reads — short-lived sessions."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, Optional

from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


class GatewaySettingsRepository:
    """Read/write access to gateway settings (single-row table).

    Uses a session_factory so each call opens its own short-lived session
    and closes it on exit — avoids stale-session bugs in long-running
    background loops that read a setting every cycle.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def get(self) -> Optional[GatewaySettingsModel]:
        """Return the singleton settings row, or None if uninitialized.

        Detached from the short-lived session via ``expunge`` so callers
        can read attributes without the session being open.
        """
        session = self._session_factory()
        try:
            row = session.query(GatewaySettingsModel).first()
            if row is None:
                return None
            session.expunge(row)
            return row
        finally:
            session.close()

    def update(self, **kwargs: Any) -> GatewaySettingsModel:
        """Sparse update of the settings row, returning the saved model.

        Creates the singleton row if it does not yet exist. Unknown columns
        raise ``AttributeError`` from SQLAlchemy, which surfaces as a
        request-time 500 — intentional, callers must validate keys first.
        """
        session = self._session_factory()
        try:
            row = session.query(GatewaySettingsModel).first()
            if row is None:
                row = GatewaySettingsModel(**kwargs)
                session.add(row)
            else:
                for key, value in kwargs.items():
                    setattr(row, key, value)
            session.commit()
            session.refresh(row)
            session.expunge(row)
            return row
        finally:
            session.close()
