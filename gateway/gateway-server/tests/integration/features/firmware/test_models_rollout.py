# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for FirmwareRollout model.

Tests for multi-processor rollout orchestration model.
"""

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.firmware.firmware_state import (
    DeviceRolloutState,
    ProcessorState,
    ProcessorStatus,
    RolloutState,
    RolloutStatus,
    StageState,
)
from src.core.firmware.use_cases.rollout_coordinator import RolloutCoordinator
from src.core.firmware.use_cases.rollout_history_ring import RolloutHistoryRing
from src.core.shared.bulk_jobs.event_log import EventLog
from src.infrastructure.database import Base
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout


class TestFirmwareRolloutModel:
    """Tests for FirmwareRollout model."""

    @pytest.fixture
    def db_session(self) -> Generator[Any, None, None]:
        """Create in-memory database for testing."""
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)  # noqa: N806
        session = Session()
        yield session
        session.close()

    def test_create_rollout(self, db_session: Any) -> None:
        """Test creating a firmware rollout."""
        rollout = FirmwareRollout(
            rollout_id="ro_abc123def456",
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001", "node-002", "node-003"],
            firmware_targets={"main": "1.2.3", "coproc": "2.0.1", "envsns": "0.9.0"},
            stage_percentages=[5, 25, 100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            status="active",
            finalized_at=None,
        )
        db_session.add(rollout)
        db_session.commit()

        result = db_session.query(FirmwareRollout).filter_by(rollout_id="ro_abc123def456").first()
        assert result is not None
        assert result.rollout_id == "ro_abc123def456"
        assert result.created_by == "admin"
        assert result.node_ids == ["node-001", "node-002", "node-003"]
        assert result.firmware_targets == {
            "main": "1.2.3",
            "coproc": "2.0.1",
            "envsns": "0.9.0",
        }
        assert result.stage_percentages == [5, 25, 100]
        assert result.auto_advance_stages is False
        assert result.auto_pause_threshold is None
        assert result.status == "active"
        assert result.finalized_at is None

    def test_rollout_status_constraint_valid(self, db_session: Any) -> None:
        """Test that valid status values are accepted."""
        valid_statuses = ["active", "paused", "completed", "failed", "cancelled"]

        for idx, status in enumerate(valid_statuses):
            rollout = FirmwareRollout(
                rollout_id=f"ro_test{idx}",
                created_at=datetime.now(UTC),
                created_by="admin",
                node_ids=["node-001"],
                firmware_targets={"main": "1.0.0"},
                stage_percentages=[100],
                auto_advance_stages=False,
                status=status,
            )
            db_session.add(rollout)

        db_session.commit()

        # Verify all were created
        count = db_session.query(FirmwareRollout).count()
        assert count == len(valid_statuses)

    def test_rollout_with_auto_advance(self, db_session: Any) -> None:
        """Test rollout with auto-advance enabled and threshold set."""
        rollout = FirmwareRollout(
            rollout_id="ro_autoadvance",
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001", "node-002"],
            firmware_targets={"main": "1.0.0"},
            stage_percentages=[10, 50, 100],
            auto_advance_stages=True,
            auto_pause_threshold=20,
            status="active",
        )
        db_session.add(rollout)
        db_session.commit()

        result = db_session.query(FirmwareRollout).filter_by(rollout_id="ro_autoadvance").first()
        assert result is not None
        assert result.auto_advance_stages is True
        assert result.auto_pause_threshold == 20

    def test_rollout_finalized(self, db_session: Any) -> None:
        """Test rollout with finalized timestamp."""
        finalized_time = datetime.now(UTC)
        rollout = FirmwareRollout(
            rollout_id="ro_finalized",
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001"],
            firmware_targets={"main": "1.0.0"},
            stage_percentages=[100],
            auto_advance_stages=False,
            status="completed",
            finalized_at=finalized_time,
        )
        db_session.add(rollout)
        db_session.commit()

        result = db_session.query(FirmwareRollout).filter_by(rollout_id="ro_finalized").first()
        assert result is not None
        assert result.status == "completed"
        assert result.finalized_at is not None


class TestRolloutRetention:
    """Integration tests verifying completed rollouts stay in memory for 24h."""

    @pytest.fixture
    def db_session(self) -> Generator[Any, None, None]:
        """Create in-memory database with all tables."""
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)  # noqa: N806
        session = Session()
        yield session
        session.close()

    @pytest.fixture
    def coordinator(self, db_session: Any, tmp_path: Path) -> Any:
        """Create a RolloutCoordinator with an in-memory DB and mock dependencies."""
        mock_node_service = Mock()
        coord = RolloutCoordinator(
            db=db_session,
            node_adapter=mock_node_service,
            event_log=EventLog(),
            history_ring=RolloutHistoryRing(),
            settings_path=tmp_path / "firmware_settings.json",
            spawner=Mock(),
        )
        return coord

    def _make_completed_rollout_state(self, rollout_id: str) -> RolloutState:
        """Build a RolloutState whose single device is COMPLETED."""
        now = datetime.now(UTC)
        device = DeviceRolloutState(
            node_id="node-001",
            stage_number=0,
            processors={
                "main": ProcessorState(
                    processor="main",
                    target_version="2.0.0",
                    status=ProcessorStatus.COMPLETED,
                )
            },
        )
        stage = StageState(stage_number=0, target_percentage=100, device_ids={"node-001"})
        return RolloutState(
            rollout_id=rollout_id,
            node_ids=["node-001"],
            firmware_targets={"main": "2.0.0"},
            stage_percentages=[100],
            auto_advance_stages=False,
            auto_pause_threshold=None,
            scheduled_for=None,
            status=RolloutStatus.ACTIVE,
            devices={"node-001": device},
            stages=[stage],
            created_at=now,
            last_update_at=now,
        )

    def _add_db_rollout(self, db_session: Any, rollout_id: str) -> FirmwareRollout:
        """Insert a matching FirmwareRollout record into the DB."""
        db_rollout = FirmwareRollout(
            rollout_id=rollout_id,
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001"],
            firmware_targets={"main": "2.0.0"},
            stage_percentages=[100],
            auto_advance_stages=False,
            status="active",
        )
        db_session.add(db_rollout)
        db_session.commit()
        return db_rollout

    @pytest.mark.integration
    def test_finalized_rollout_moves_to_history_ring(self, coordinator: Any, db_session: Any) -> None:
        """Finalization moves the rollout out of _active_rollouts into the
        in-memory history ring (retention without a DB-backed history)."""
        rollout_id = "ro_retention_test"
        rollout = self._make_completed_rollout_state(rollout_id)
        self._add_db_rollout(db_session, rollout_id)
        coordinator._active_rollouts[rollout_id] = rollout

        coordinator._finalize_rollout(rollout)

        assert rollout_id not in coordinator._active_rollouts
        entry = coordinator._history_ring.get_by_id(rollout_id)
        assert entry is not None
        assert entry.status == "completed"
        assert entry.finalized_at is not None

    @pytest.mark.integration
    @pytest.mark.asyncio
    async def test_list_and_detail_work_after_finalization(self, coordinator: Any, db_session: Any) -> None:
        """list_rollouts and get_rollout_status must return completed rollouts."""
        rollout_id = "ro_list_detail_test"
        rollout = self._make_completed_rollout_state(rollout_id)
        self._add_db_rollout(db_session, rollout_id)
        coordinator._active_rollouts[rollout_id] = rollout

        coordinator._finalize_rollout(rollout)

        # list_rollouts must include the completed rollout
        rollouts = await coordinator.list_rollouts()
        ids_in_list = [r["rollout_id"] for r in rollouts]
        assert rollout_id in ids_in_list

        # get_rollout_status must not return None for the completed rollout
        detail = await coordinator.get_rollout_status(rollout_id)
        assert detail is not None
        assert detail["status"] == "completed"
