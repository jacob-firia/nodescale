# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Redeemed assertion ids — the replay guard for cloud-signed sessions.

A verified assertion is a bearer token: whoever holds it can spend it, and an
offline gateway has no way to ask the cloud whether one was revoked. Single use
is therefore what bounds the damage of a token leaking into a shell history, a
log line, or a terminal someone walked away from.

Durable rather than in-memory on purpose. The gateway-server container restarts
often — on every deploy — and an in-memory set would forget every
redemption on the way down, silently reopening the replay window for any token
still inside its one-hour life.

Write volume is negligible against the SD card: one row per redemption, and a
redemption buys a 24 h session, so this is roughly one row per agent per day
against a baseline of node polls, at least a hundred thousand a day on a
large site, already driving property_sync,
mesh_rollups and audit_log. Rows are evicted once the token they guard has
expired — after that a replay fails on ``exp`` anyway — so the table self-empties
and never grows.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class AssertionJtiModel(Base):
    """One redeemed assertion, kept only until the assertion itself expires."""

    __tablename__ = "assertion_jti"
    __table_args__ = (Index("ix_assertion_jti_expires_at", "expires_at"),)

    #: The token's ``jti``. Primary key, so a concurrent double-redeem loses on
    #: the uniqueness constraint rather than on a check-then-insert race.
    jti: Mapped[str] = mapped_column(String, primary_key=True)

    #: When the guarded assertion expires (plus the verifier's leeway). Past this
    #: the row is redundant — the token fails on exp — so it is deleted.
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    #: When it was redeemed. Not used for enforcement; it is the audit answer to
    #: "when did this session actually get minted".
    redeemed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
