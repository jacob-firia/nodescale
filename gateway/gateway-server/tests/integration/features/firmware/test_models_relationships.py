# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for FirmwareRollout and FirmwareUpdateBatch relationships.

Tests for the one-to-many relationship between rollouts and batches.
"""

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.infrastructure.database import Base
from src.infrastructure.persistence.models.firmware_models import FirmwareRollout, FirmwareUpdateBatch


class TestRolloutBatchRelationship:
    """Tests for FirmwareRollout and FirmwareUpdateBatch relationship."""

    @pytest.fixture
    def db_session(self) -> Generator[Any, None, None]:
        """Create in-memory database for testing."""
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)  # noqa: N806
        session = Session()
        yield session
        session.close()

    def test_rollout_with_batches(self, db_session: Any) -> None:
        """Test that a rollout can have multiple batches."""
        # Create rollout
        rollout = FirmwareRollout(
            rollout_id="ro_multi",
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001", "node-002"],
            firmware_targets={"main": "1.2.3", "coproc": "2.0.1"},
            stage_percentages=[100],
            auto_advance_stages=False,
            status="active",
        )
        db_session.add(rollout)
        db_session.commit()

        # Create batches associated with rollout
        batch1 = FirmwareUpdateBatch(
            batch_id="batch-main-001",
            processor="main",
            target_version="1.2.3",
            node_ids=["node-001"],
            status="pending",
            total_count=1,
            created_at=datetime.now(UTC),
            created_by="admin",
            rollout_id="ro_multi",
        )
        batch2 = FirmwareUpdateBatch(
            batch_id="batch-coproc-001",
            processor="coproc",
            target_version="2.0.1",
            node_ids=["node-001"],
            status="pending",
            total_count=1,
            created_at=datetime.now(UTC),
            created_by="admin",
            rollout_id="ro_multi",
        )
        db_session.add(batch1)
        db_session.add(batch2)
        db_session.commit()

        # Verify relationship via query
        result = db_session.query(FirmwareRollout).filter_by(rollout_id="ro_multi").first()
        assert result is not None
        assert len(result.batches) == 2

        # Verify batches have correct rollout_id
        batch_rollout_ids = [b.rollout_id for b in result.batches]
        assert all(rid == "ro_multi" for rid in batch_rollout_ids)

    def test_batch_without_rollout(self, db_session: Any) -> None:
        """Test backward compatibility - batch without rollout_id."""
        # Create batch without rollout_id (legacy flow)
        batch = FirmwareUpdateBatch(
            batch_id="batch-legacy",
            processor="main",
            target_version="1.0.0",
            node_ids=["node-001"],
            status="pending",
            total_count=1,
            created_at=datetime.now(UTC),
            created_by="admin",
            rollout_id=None,  # No rollout association
        )
        db_session.add(batch)
        db_session.commit()

        result = db_session.query(FirmwareUpdateBatch).filter_by(batch_id="batch-legacy").first()
        assert result is not None
        assert result.rollout_id is None
        assert result.rollout is None

    def test_batch_rollout_relationship(self, db_session: Any) -> None:
        """Test that batch can access its rollout via relationship."""
        # Create rollout
        rollout = FirmwareRollout(
            rollout_id="ro_rel_test",
            created_at=datetime.now(UTC),
            created_by="admin",
            node_ids=["node-001"],
            firmware_targets={"main": "1.0.0"},
            stage_percentages=[100],
            auto_advance_stages=False,
            status="active",
        )
        db_session.add(rollout)
        db_session.commit()

        # Create batch with rollout
        batch = FirmwareUpdateBatch(
            batch_id="batch-rel-test",
            processor="main",
            target_version="1.0.0",
            node_ids=["node-001"],
            status="pending",
            total_count=1,
            created_at=datetime.now(UTC),
            created_by="admin",
            rollout_id="ro_rel_test",
        )
        db_session.add(batch)
        db_session.commit()

        # Query batch and verify rollout relationship
        result = db_session.query(FirmwareUpdateBatch).filter_by(batch_id="batch-rel-test").first()
        assert result is not None
        assert result.rollout is not None
        assert result.rollout.rollout_id == "ro_rel_test"
        assert result.rollout.created_by == "admin"
