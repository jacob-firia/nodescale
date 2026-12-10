# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MfotaSessionRepository round-trips a campaign through SQLite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.mfota.entities import Campaign, CampaignStatus, CurvePoint, PassRecord, PauseReason
from src.infrastructure.database import Base, register_models
from src.infrastructure.persistence.repositories.mfota_sessions import MfotaSessionRepository
from tests._products import default_test_packs

pytestmark = pytest.mark.unit

T0 = datetime(2026, 9, 24, 12, tzinfo=UTC)


@pytest.fixture
def repo() -> Any:
    register_models(default_test_packs())
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return MfotaSessionRepository(sessionmaker(bind=engine))


def _campaign(campaign_id: str = "c-1", created_at: datetime = T0) -> Campaign:
    return Campaign(
        campaign_id=campaign_id,
        processor="main",
        version="7.1",
        image_id=0xFE4B35C0,
        image_size=455_940,
        frag_size=1144,
        frag_count=399,
        packets_per_pass=549,
        rate_pps=0.5,
        parity=True,
        node_ids=["node-1", "node-2"],
        created_by="op",
        created_at=created_at,
    )


def test_empty(repo: MfotaSessionRepository) -> None:
    assert repo.load_latest() is None


def test_round_trip(repo: MfotaSessionRepository) -> None:
    c = _campaign()
    c.status, c.pause_reason, c.pause_detail = CampaignStatus.PAUSED, PauseReason.IDLE_GUARD, "no gain"
    c.pass_number, c.next_packet, c.packets_sent = 3, 120, 1218
    c.baseline_poll_success = 0.97
    c.mesh_id = "2p4ghz"
    c.pass_start_pct = {"node-1": 40, "node-2": 0}
    c.last_pass_gainers = ["node-1"]
    c.passes = [PassRecord(number=1, ended_at=T0 + timedelta(minutes=18), staged=0, gained=1)]
    c.curve = [CurvePoint(at=T0 + timedelta(minutes=1), fraction=0.02)]
    repo.save(c)
    assert repo.load_latest() == c


def test_save_updates_in_place_and_latest_is_newest(repo: MfotaSessionRepository) -> None:
    old = _campaign("c-old", T0)
    repo.save(old)
    old.status = CampaignStatus.STOPPED
    old.stopped_at = T0 + timedelta(hours=1)
    repo.save(old)
    repo.save(_campaign("c-new", T0 + timedelta(days=1)))
    latest = repo.load_latest()
    assert latest is not None
    assert latest.campaign_id == "c-new"
