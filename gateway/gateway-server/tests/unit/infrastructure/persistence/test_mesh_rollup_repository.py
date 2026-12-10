# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The mesh rollup repository, against a really-migrated database.

Same reasoning as the notes repository tests: production runs ``alembic upgrade
head``, never ``create_all``, so a repository asserted against ORM metadata can
pass here and fail on a box in a field. Running the real migration is also the
only check that the migration itself is well-formed.

What is pinned here is what the trend charts depend on: that a window written
once stays written once (a restart mid-flush must not double-count minutes that
are already stored), that a range read comes back in drawing order, and that the
prune boundary keeps the seven days the "7 d" range promises rather than six.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.observability.mesh_rollup import MeshRollup
from src.infrastructure.persistence.repositories.mesh_rollups import (
    RETENTION_DAYS,
    MeshRollupRepository,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

pytestmark = pytest.mark.unit

NOON = datetime(2026, 8, 14, 12, 0, tzinfo=UTC)


@pytest.fixture
def session_factory(tmp_path: Path) -> Iterator[Any]:
    """A migrated SQLite file. No node rows: rollups deliberately have no
    foreign key, because an uncommissioned node's history is worth keeping."""
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "gateway.db"
    engine = create_engine(f"sqlite:///{db_path}")

    alembic_ini = Path(__file__).resolve().parents[4] / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    with engine.connect() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
        conn.commit()

    yield sessionmaker(bind=engine)
    engine.dispose()


@pytest.fixture
def repo(session_factory: Any) -> MeshRollupRepository:
    return MeshRollupRepository(session_factory=session_factory)


def _rollup(
    node_id: str = "N-1",
    *,
    mesh: str = "subghz",
    start: datetime = NOON,
    minutes: int = 10,
    polls: int = 40,
    responses: int = 39,
    success_pct: float | None = 97.5,
    rssi: tuple[int | None, int | None, int] = (72, 65, 10),
) -> MeshRollup:
    avg, worst, samples = rssi
    return MeshRollup(
        node_id=node_id,
        mesh=mesh,
        bucket_start=start,
        bucket_end=start + timedelta(minutes=minutes),
        polls=polls,
        responses=responses,
        success_pct=success_pct,
        rssi_avg_pct=avg,
        rssi_worst_pct=worst,
        rssi_samples=samples,
        latency_p50_ms=120.0,
        latency_p95_ms=340.0,
    )


class TestWritingAWindow:
    def test_it_stores_everything_the_charts_read(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup()])

        stored = repo.read_range(since=NOON - timedelta(hours=1))
        assert len(stored) == 1
        row = stored[0]
        assert row.node_id == "N-1"
        assert row.mesh == "subghz"
        assert (row.polls, row.responses, row.success_pct) == (40, 39, 97.5)
        assert (row.rssi_avg_pct, row.rssi_worst_pct, row.rssi_samples) == (72, 65, 10)
        assert (row.latency_p50_ms, row.latency_p95_ms) == (120.0, 340.0)

    def test_it_writes_every_node_in_the_window(self, repo: MeshRollupRepository) -> None:
        written = repo.write_window([_rollup("N-1"), _rollup("N-2"), _rollup("N-3")])

        assert written == 3
        assert len(repo.read_range(since=NOON - timedelta(hours=1))) == 3

    def test_an_empty_window_is_not_an_error(self, repo: MeshRollupRepository) -> None:
        """A gateway with no nodes yet still ticks; it just has nothing to say."""
        assert repo.write_window([]) == 0

    def test_a_node_with_no_rssi_samples_still_gets_a_row(self, repo: MeshRollupRepository) -> None:
        """Its poll counts are the point; the RSSI columns are honestly null."""
        repo.write_window([_rollup(rssi=(None, None, 0))])

        row = repo.read_range(since=NOON - timedelta(hours=1))[0]
        assert row.rssi_avg_pct is None
        assert row.rssi_worst_pct is None
        assert row.rssi_samples == 0

    def test_an_unpolled_node_stores_a_null_success_rather_than_zero(self, repo: MeshRollupRepository) -> None:
        """Zero would render as a total outage; the node was simply not reached."""
        repo.write_window([_rollup(polls=0, responses=0, success_pct=None)])

        assert repo.read_range(since=NOON - timedelta(hours=1))[0].success_pct is None


class TestTheWindowStaysWrittenOnce:
    def test_rewriting_the_same_window_adds_nothing(self, repo: MeshRollupRepository) -> None:
        """The grey gap band means "no row here", so a duplicate would silently
        double-count a window that is already stored."""
        repo.write_window([_rollup()])
        second = repo.write_window([_rollup()])

        assert second == 0
        assert len(repo.read_range(since=NOON - timedelta(hours=1))) == 1

    def test_a_partial_replay_writes_only_what_is_missing(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup("N-1")])

        written = repo.write_window([_rollup("N-1"), _rollup("N-2")])

        assert written == 1
        assert {r.node_id for r in repo.read_range(since=NOON - timedelta(hours=1))} == {"N-1", "N-2"}

    def test_the_same_node_in_a_later_window_is_a_new_row(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup("N-1", start=NOON)])
        repo.write_window([_rollup("N-1", start=NOON + timedelta(minutes=10))])

        assert len(repo.read_range(since=NOON - timedelta(hours=1))) == 2


class TestReadingARange:
    def test_it_comes_back_oldest_first(self, repo: MeshRollupRepository) -> None:
        """Every caller is drawing a line left to right."""
        for offset in (20, 0, 10):
            repo.write_window([_rollup(start=NOON + timedelta(minutes=offset))])

        starts = [r.bucket_start for r in repo.read_range(since=NOON - timedelta(hours=1))]
        assert starts == sorted(starts)

    def test_it_excludes_windows_before_the_range(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup(start=NOON - timedelta(days=2))])
        repo.write_window([_rollup(start=NOON)])

        rows = repo.read_range(since=NOON - timedelta(hours=1))
        assert len(rows) == 1

    def test_it_honours_an_upper_bound(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup(start=NOON)])
        repo.write_window([_rollup(start=NOON + timedelta(hours=3))])

        rows = repo.read_range(since=NOON - timedelta(hours=1), until=NOON + timedelta(hours=1))
        assert len(rows) == 1

    def test_it_can_narrow_to_one_node(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup("N-1"), _rollup("N-2")])

        rows = repo.read_range(since=NOON - timedelta(hours=1), node_id="N-2")
        assert [r.node_id for r in rows] == ["N-2"]

    def test_it_can_narrow_to_one_mesh(self, repo: MeshRollupRepository) -> None:
        """Each mesh's trends are drawn by themselves."""
        repo.write_window([_rollup("N-1"), _rollup("TH-1", mesh="2p4ghz")])

        rows = repo.read_range(since=NOON - timedelta(hours=1), mesh="2p4ghz")
        assert [(r.node_id, r.mesh) for r in rows] == [("TH-1", "2p4ghz")]

    def test_an_empty_range_is_an_empty_list(self, repo: MeshRollupRepository) -> None:
        assert repo.read_range(since=NOON) == []


class TestPruning:
    def test_it_removes_rows_past_the_horizon(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup(start=NOON - timedelta(days=RETENTION_DAYS + 1))])

        removed = repo.prune(now=NOON)

        assert removed == 1
        assert repo.read_range(since=NOON - timedelta(days=365)) == []

    def test_it_keeps_the_full_range_the_chart_promises(self, repo: MeshRollupRepository) -> None:
        """Six days of history behind a "7 d" selector is a lie the chart tells
        without knowing it."""
        repo.write_window([_rollup(start=NOON - timedelta(days=RETENTION_DAYS) + timedelta(hours=1))])

        assert repo.prune(now=NOON) == 0
        assert len(repo.read_range(since=NOON - timedelta(days=365))) == 1

    def test_it_keeps_today(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup(start=NOON)])

        assert repo.prune(now=NOON) == 0

    def test_pruning_an_empty_table_is_not_an_error(self, repo: MeshRollupRepository) -> None:
        assert repo.prune(now=NOON) == 0

    def test_it_prunes_only_the_old_rows(self, repo: MeshRollupRepository) -> None:
        repo.write_window([_rollup("N-1", start=NOON - timedelta(days=30))])
        repo.write_window([_rollup("N-1", start=NOON)])

        assert repo.prune(now=NOON) == 1
        assert len(repo.read_range(since=NOON - timedelta(days=365))) == 1


class TestTimezoneHandling:
    def test_a_naive_timestamp_reads_back_the_same_way(self, repo: MeshRollupRepository) -> None:
        """Storage is naive-UTC throughout this database, and a caller passing
        one must not land in a different row than a caller passing aware."""
        naive = NOON.replace(tzinfo=None)
        repo.write_window([_rollup(start=naive)])

        # The aware form of the same instant collides with the stored row.
        assert repo.write_window([_rollup(start=NOON)]) == 0
