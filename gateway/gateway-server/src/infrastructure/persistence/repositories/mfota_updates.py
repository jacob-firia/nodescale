# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast update persistence, satisfying ``UpdateRepoPort``.

A fresh session per call: the update loop and the HTTP handlers both save.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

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
from src.infrastructure.persistence.models.mfota_update_models import MfotaUpdateRow

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.orm import Session


def _utc(dt: datetime | None) -> datetime | None:
    """SQLite drops the zone; everything stored is UTC."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _dt(raw: str | None) -> datetime | None:
    return _utc(datetime.fromisoformat(raw)) if raw else None


class MfotaUpdateRepository:
    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def load_latest(self) -> Update | None:
        session = self._session_factory()
        try:
            row = session.query(MfotaUpdateRow).order_by(MfotaUpdateRow.created_at.desc()).first()
            return _to_update(row) if row is not None else None
        finally:
            session.close()

    def save(self, update: Update) -> None:
        session = self._session_factory()
        try:
            row = session.get(MfotaUpdateRow, update.update_id) or MfotaUpdateRow(update_id=update.update_id)
            _apply(row, update)
            session.add(row)
            session.commit()
        finally:
            session.close()


def _apply(row: MfotaUpdateRow, u: Update) -> None:
    row.created_at = u.created_at
    row.created_by = u.created_by
    row.mesh_id = u.mesh_id
    row.node_ids = list(u.node_ids)
    row.steps = [_step_out(s) for s in u.steps]
    row.status = u.status.value
    row.pause_reason = u.pause_reason.value if u.pause_reason else None
    row.pause_detail = u.pause_detail
    row.ended_at = u.ended_at
    row.step_index = u.step_index
    row.results = {w: _result_out(r) for w, r in u.results.items()}


def _step_out(s: UpdateStep) -> dict[str, Any]:
    return {
        "processor": s.processor,
        "version": s.version,
        "phase": s.phase.value,
        "campaign_id": s.campaign_id,
        "node_ids": list(s.node_ids),
        "started_at": _iso(s.started_at),
        "apply_started_at": _iso(s.apply_started_at),
        "ended_at": _iso(s.ended_at),
        "staged_ids": list(s.staged_ids),
        "applies": {
            w: {"first": _iso(a.first_written_at), "last": _iso(a.last_written_at), "writes": a.writes}
            for w, a in s.applies.items()
        },
        "applied_ids": list(s.applied_ids),
        "failed_ids": list(s.failed_ids),
    }


def _step_in(d: dict[str, Any]) -> UpdateStep:
    return UpdateStep(
        processor=d["processor"],
        version=d["version"],
        phase=StepPhase(d["phase"]),
        campaign_id=d.get("campaign_id"),
        node_ids=list(d.get("node_ids", [])),
        started_at=_dt(d.get("started_at")),
        apply_started_at=_dt(d.get("apply_started_at")),
        ended_at=_dt(d.get("ended_at")),
        staged_ids=list(d.get("staged_ids", [])),
        applies={
            w: ApplyRecord(
                first_written_at=_dt(a["first"]),  # type: ignore[arg-type]
                last_written_at=_dt(a["last"]),  # type: ignore[arg-type]
                writes=int(a["writes"]),
            )
            for w, a in d.get("applies", {}).items()
        },
        applied_ids=list(d.get("applied_ids", [])),
        failed_ids=list(d.get("failed_ids", [])),
    )


def _result_out(r: NodeResult) -> dict[str, Any]:
    return {
        "outcome": r.outcome.value,
        "step": r.step,
        "reason": r.reason.value if r.reason else None,
        "detail": r.detail,
        "pct": r.pct,
    }


def _result_in(d: dict[str, Any]) -> NodeResult:
    return NodeResult(
        outcome=NodeOutcome(d["outcome"]),
        step=d.get("step"),
        reason=NotUpdatedReason(d["reason"]) if d.get("reason") else None,
        detail=d.get("detail"),
        pct=d.get("pct"),
    )


def _to_update(row: MfotaUpdateRow) -> Update:
    return Update(
        update_id=row.update_id,
        mesh_id=row.mesh_id,
        node_ids=list(row.node_ids),
        steps=[_step_in(s) for s in row.steps],
        created_by=row.created_by,
        created_at=_utc(row.created_at),  # type: ignore[arg-type]
        status=UpdateStatus(row.status),
        pause_reason=UpdatePauseReason(row.pause_reason) if row.pause_reason else None,
        pause_detail=row.pause_detail,
        ended_at=_utc(row.ended_at),
        step_index=row.step_index,
        results={str(w): _result_in(r) for w, r in row.results.items()},
    )
