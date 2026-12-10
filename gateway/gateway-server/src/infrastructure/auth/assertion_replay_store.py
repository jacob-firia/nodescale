# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Single-use enforcement for redeemed assertions.

An offline gateway cannot revoke a token, so the only bound on a leaked one is
that it works exactly once and then never again.

The insert IS the check. Testing for a row and then writing one leaves a window
where two concurrent redemptions of the same token both see an empty table and
both succeed — which is precisely the race an attacker replaying a captured
token would try to hit. Letting the primary key reject the second insert closes
it in the database rather than in application timing.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError

from src.core.shared.clock import now
from src.infrastructure.persistence.models.assertion_jti_model import AssertionJtiModel

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


class AssertionReplayStore:
    """Records redeemed assertion ids and refuses a second redemption."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def claim(self, jti: str, expires_at: datetime, leeway_seconds: int = 0) -> bool:
        """Record a redemption, or report that this token was already spent.

        Args:
            jti: The assertion's unique id.
            expires_at: The assertion's expiry. The row is kept until then (plus
                leeway); afterwards a replay fails on ``exp`` anyway.
            leeway_seconds: The verifier's clock tolerance, so the row outlives
                the last moment the token could still be accepted.

        Returns:
            True if this is the first redemption, False if it was already used.
        """
        row = AssertionJtiModel(
            jti=jti,
            expires_at=expires_at + timedelta(seconds=leeway_seconds),
            redeemed_at=now(),
        )
        try:
            self._db.add(row)
            self._db.commit()
        except IntegrityError:
            # The primary key did its job: someone already spent this token.
            self._db.rollback()
            return False
        return True

    def evict_expired(self) -> int:
        """Delete rows whose assertion can no longer be accepted anyway.

        Keeps the table self-emptying — it exists to stop replays inside a
        token's one-hour life, not to accumulate a history on an SD card.

        Returns:
            Number of rows removed.
        """
        deleted = (
            self._db.query(AssertionJtiModel)
            .filter(AssertionJtiModel.expires_at <= now())
            .delete(synchronize_session=False)
        )
        self._db.commit()
        if deleted:
            log.debug("Evicted %d expired assertion jti row(s)", deleted)
        return int(deleted)
