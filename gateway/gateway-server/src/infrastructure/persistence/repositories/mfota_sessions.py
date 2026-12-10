# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast FOTA campaign persistence — satisfies ``CampaignRepoPort``.

A fresh session per call: the campaign loop and the HTTP handlers both save.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from src.core.mfota.entities import Campaign, CampaignStatus, CurvePoint, PassRecord, PauseReason
from src.infrastructure.persistence.models.mfota_models import MfotaSession

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session


def _utc(dt: datetime | None) -> datetime | None:
    """SQLite drops the zone; everything stored is UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class MfotaSessionRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def load_latest(self) -> Campaign | None:
        session = self._session_factory()
        try:
            row = session.query(MfotaSession).order_by(MfotaSession.created_at.desc()).first()
            return _to_campaign(row) if row is not None else None
        finally:
            session.close()

    def save(self, campaign: Campaign) -> None:
        session = self._session_factory()
        try:
            row = session.get(MfotaSession, campaign.campaign_id) or MfotaSession(campaign_id=campaign.campaign_id)
            _apply(row, campaign)
            session.add(row)
            session.commit()
        finally:
            session.close()


def _apply(row: MfotaSession, c: Campaign) -> None:
    row.created_at = c.created_at
    row.created_by = c.created_by
    row.processor = c.processor
    row.version = c.version
    row.image_id = c.image_id
    row.image_size = c.image_size
    row.frag_size = c.frag_size
    row.frag_count = c.frag_count
    row.packets_per_pass = c.packets_per_pass
    row.rate_pps = c.rate_pps
    row.parity = c.parity
    row.node_ids = list(c.node_ids)
    row.status = c.status.value
    row.pause_reason = c.pause_reason.value if c.pause_reason else None
    row.pause_detail = c.pause_detail
    row.stopped_at = c.stopped_at
    row.pass_number = c.pass_number
    row.next_packet = c.next_packet
    row.packets_sent = c.packets_sent
    row.baseline_poll_success = c.baseline_poll_success
    row.pass_start_pct = dict(c.pass_start_pct)
    row.last_pass_gainers = list(c.last_pass_gainers)
    row.passes = [
        {"number": p.number, "ended_at": p.ended_at.isoformat(), "staged": p.staged, "gained": p.gained}
        for p in c.passes
    ]
    row.curve = [{"at": p.at.isoformat(), "fraction": p.fraction} for p in c.curve]
    row.curve_interval_s = c.curve_interval_s
    row.mesh_id = c.mesh_id


def _to_campaign(row: MfotaSession) -> Campaign:
    return Campaign(
        campaign_id=row.campaign_id,
        processor=row.processor,
        version=row.version,
        image_id=row.image_id,
        image_size=row.image_size,
        frag_size=row.frag_size,
        frag_count=row.frag_count,
        packets_per_pass=row.packets_per_pass,
        rate_pps=row.rate_pps,
        parity=row.parity,
        node_ids=list(row.node_ids),
        created_by=row.created_by,
        created_at=_utc(row.created_at),  # type: ignore[arg-type]
        status=CampaignStatus(row.status),
        pause_reason=PauseReason(row.pause_reason) if row.pause_reason else None,
        pause_detail=row.pause_detail,
        stopped_at=_utc(row.stopped_at),
        pass_number=row.pass_number,
        next_packet=row.next_packet,
        packets_sent=row.packets_sent,
        pass_start_pct={str(k): int(v) for k, v in row.pass_start_pct.items()},
        last_pass_gainers=list(row.last_pass_gainers),
        passes=[
            PassRecord(
                number=p["number"],
                ended_at=datetime.fromisoformat(p["ended_at"]),
                staged=p["staged"],
                gained=p["gained"],
            )
            for p in row.passes
        ],
        curve=[CurvePoint(at=datetime.fromisoformat(p["at"]), fraction=p["fraction"]) for p in row.curve],
        curve_interval_s=row.curve_interval_s,
        baseline_poll_success=row.baseline_poll_success,
        mesh_id=row.mesh_id,
    )
