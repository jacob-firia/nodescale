# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Repository for per-node mesh rollups.

Holds a session_factory (not a long-lived session), same shape as
``DeviceNoteRepository`` and ``AuditLogRepository``: each call opens a
short-lived session, commits where it writes, and closes.

Reads are detached — callers get ``core.observability.mesh_rollup.MeshRollup``
values, not ORM instances, because the session is closed before the router sees
them and a lazily-loaded attribute on a detached instance raises at render time
rather than here.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence  # noqa: TC003
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from src.core.observability.mesh_rollup import MeshRollup

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

#: How long rollups are kept. Seven days is what the "7 d" trend range promises,
#: and one day past it buys nothing a reader can see.
RETENTION_DAYS = 7


def _naive(ts: datetime) -> datetime:
    """Storage is naive-UTC throughout this database; normalise before writing.

    A tz-aware value compared against a naive column raises on some backends and
    silently compares wrong on others, and this table is only ever queried by
    time range.
    """
    return ts.astimezone(UTC).replace(tzinfo=None) if ts.tzinfo is not None else ts


class MeshRollupRepository:
    """Reads and writes rows in ``mesh_rollups``.

    Implements ``src.core.observability.ports.MeshRollupRepoPort``.
    """

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def write_window(self, rollups: Sequence[MeshRollup]) -> int:
        """Persist one flush window's rows, all in a single transaction.

        One transaction per interval is the whole flash-wear discipline: the
        gateway runs off an SD card and the poll rate is measured in seconds, so
        per-poll writes are out and per-node writes would multiply the commit
        count by the site's node count for no benefit.

        Returns the number of rows written. Rows that collide with an existing
        ``(node_id, bucket_start)`` are skipped rather than raising: the
        unique constraint exists to stop a restart mid-flush from double-counting
        a window, and losing the duplicate is the correct outcome, not an error
        worth taking the flush down for.
        """
        if not rollups:
            return 0

        from sqlalchemy.exc import IntegrityError

        from src.infrastructure.persistence.models.mesh_rollup_model import MeshRollupModel

        session = self._session_factory()
        try:
            existing = {
                (w, b)
                for w, b in session.query(MeshRollupModel.node_id, MeshRollupModel.bucket_start)
                .filter(MeshRollupModel.bucket_start.in_([_naive(r.bucket_start) for r in rollups]))
                .all()
            }
            written = 0
            for rollup in rollups:
                key = (rollup.node_id, _naive(rollup.bucket_start))
                if key in existing:
                    continue
                session.add(
                    MeshRollupModel(
                        node_id=rollup.node_id,
                        mesh=rollup.mesh,
                        bucket_start=_naive(rollup.bucket_start),
                        bucket_end=_naive(rollup.bucket_end),
                        polls=rollup.polls,
                        responses=rollup.responses,
                        success_pct=rollup.success_pct,
                        rssi_avg_pct=rollup.rssi_avg_pct,
                        rssi_worst_pct=rollup.rssi_worst_pct,
                        rssi_samples=rollup.rssi_samples,
                        latency_p50_ms=rollup.latency_p50_ms,
                        latency_p95_ms=rollup.latency_p95_ms,
                    )
                )
                written += 1
            session.commit()
        except IntegrityError:
            # Another writer landed the same window between the pre-check and
            # the commit. The stored row is as good as ours by construction.
            session.rollback()
            return 0
        except Exception:
            session.rollback()
            raise
        else:
            return written
        finally:
            session.close()

    def read_range(
        self,
        *,
        since: datetime,
        until: datetime | None = None,
        node_id: str | None = None,
        mesh: str | None = None,
    ) -> list[MeshRollup]:
        """Rollups in a time range, oldest first.

        Oldest-first because every caller is drawing a line left to right, and
        ordering by ``bucket_start`` then ``node_id`` keeps a flush's rows
        adjacent so a reader stepping through them sees one window at a time.
        """
        from src.infrastructure.persistence.models.mesh_rollup_model import MeshRollupModel

        session = self._session_factory()
        try:
            query = session.query(MeshRollupModel).filter(MeshRollupModel.bucket_start >= _naive(since))
            if until is not None:
                query = query.filter(MeshRollupModel.bucket_start <= _naive(until))
            if node_id is not None:
                query = query.filter(MeshRollupModel.node_id == node_id)
            if mesh is not None:
                query = query.filter(MeshRollupModel.mesh == mesh)
            rows = query.order_by(
                MeshRollupModel.bucket_start.asc(),
                MeshRollupModel.node_id.asc(),
            ).all()
            return [
                MeshRollup(
                    node_id=row.node_id,
                    mesh=row.mesh,
                    bucket_start=row.bucket_start,
                    bucket_end=row.bucket_end,
                    polls=row.polls,
                    responses=row.responses,
                    success_pct=row.success_pct,
                    rssi_avg_pct=row.rssi_avg_pct,
                    rssi_worst_pct=row.rssi_worst_pct,
                    rssi_samples=row.rssi_samples,
                    latency_p50_ms=row.latency_p50_ms,
                    latency_p95_ms=row.latency_p95_ms,
                )
                for row in rows
            ]
        finally:
            session.close()

    def prune(self, *, keep_days: int = RETENTION_DAYS, now: datetime | None = None) -> int:
        """Delete rollups older than the retention horizon. Returns rows removed.

        ``now`` is injectable so the boundary can be tested without waiting a
        week; production passes nothing.
        """
        from src.infrastructure.persistence.models.mesh_rollup_model import MeshRollupModel

        cutoff = _naive((now or datetime.now(UTC)) - timedelta(days=keep_days))
        session = self._session_factory()
        try:
            removed = (
                session.query(MeshRollupModel)
                .filter(MeshRollupModel.bucket_start < cutoff)
                .delete(synchronize_session=False)
            )
            session.commit()
        except Exception:
            session.rollback()
            raise
        else:
            return int(removed)
        finally:
            session.close()
