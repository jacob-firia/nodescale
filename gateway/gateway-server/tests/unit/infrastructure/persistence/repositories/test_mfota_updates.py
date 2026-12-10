# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MfotaUpdateRepository round-trips a multicast update through SQLite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.mfota.entities import (
    ApplyRecord,
    NodeOutcome,
    NodeResult,
    NotUpdatedReason,
    StepPhase,
    Update,
    UpdatePauseReason,
    UpdateStatus,
    UpdateStep,
)
from src.infrastructure.database import Base, register_models
from src.infrastructure.persistence.repositories.mfota_updates import MfotaUpdateRepository
from tests._products import default_test_packs

pytestmark = pytest.mark.unit

T0 = datetime(2026, 10, 12, 12, tzinfo=UTC)


@pytest.fixture
def repo() -> Any:
    register_models(default_test_packs())
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    return MfotaUpdateRepository(sessionmaker(bind=engine))


def _update(update_id: str = "u-1", created_at: datetime = T0) -> Update:
    return Update(
        update_id=update_id,
        mesh_id="2p4ghz",
        node_ids=["node-1", "node-2", "node-3"],
        steps=[UpdateStep(processor="main", version="1.2"), UpdateStep(processor="app", version="envsensor@0.3.0")],
        created_by="op",
        created_at=created_at,
    )


def test_empty(repo: MfotaUpdateRepository) -> None:
    assert repo.load_latest() is None


def test_round_trip_mid_apply(repo: MfotaUpdateRepository) -> None:
    u = _update()
    step = u.steps[0]
    step.phase = StepPhase.APPLYING
    step.campaign_id = "u-1-main"
    step.node_ids = ["node-1", "node-2", "node-3"]
    step.started_at, step.apply_started_at = T0, T0 + timedelta(minutes=20)
    step.staged_ids = ["node-2", "node-1"]
    step.applies = {"node-2": ApplyRecord(first_written_at=T0, last_written_at=T0 + timedelta(minutes=4), writes=2)}
    step.applied_ids = ["node-1"]
    u.status, u.pause_reason, u.pause_detail = UpdateStatus.PAUSED, UpdatePauseReason.GATEWAY_RESTART, "restarted"
    u.results["node-3"] = NodeResult(
        outcome=NodeOutcome.NOT_UPDATED, step="main", reason=NotUpdatedReason.STALLED, detail="stalled at 62 %", pct=62
    )
    repo.save(u)
    assert repo.load_latest() == u


def test_latest_is_the_newest(repo: MfotaUpdateRepository) -> None:
    repo.save(_update("old", T0))
    repo.save(_update("new", T0 + timedelta(hours=1)))
    latest = repo.load_latest()
    assert latest is not None
    assert latest.update_id == "new"
