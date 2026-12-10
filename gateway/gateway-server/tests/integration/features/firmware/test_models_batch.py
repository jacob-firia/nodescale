# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for FirmwareUpdateBatch model.

Per-device tasks are tracked in memory only; a batch lists its devices.
"""

from collections.abc import Generator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.infrastructure.database import Base
from src.infrastructure.persistence.models.firmware_models import FirmwareUpdateBatch


class TestFirmwareUpdateBatchModel:
    """Tests for FirmwareUpdateBatch model."""

    @pytest.fixture
    def db_session(self) -> Generator[Any, None, None]:
        """Create in-memory database for testing."""
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        Session = sessionmaker(bind=engine)  # noqa: N806
        session = Session()
        yield session
        session.close()

    def test_create_batch(self, db_session: Any) -> None:
        """Test creating a firmware update batch."""
        batch = FirmwareUpdateBatch(
            batch_id="batch-001",
            processor="main",
            target_version="1.1",
            node_ids=["node-001", "node-002", "node-003"],  # stored as a JSON array
            status="pending",
            total_count=3,
            created_at=datetime.now(UTC),
            created_by="admin",
        )
        db_session.add(batch)
        db_session.commit()

        result = db_session.query(FirmwareUpdateBatch).filter_by(batch_id="batch-001").first()
        assert result is not None
        assert result.processor == "main"
        assert result.target_version == "1.1"
        assert result.status == "pending"
        assert result.total_count == 3
        assert result.node_ids == ["node-001", "node-002", "node-003"]

    def test_batch_with_completion_counts(self, db_session: Any) -> None:
        """Test batch with completion counts."""
        batch = FirmwareUpdateBatch(
            batch_id="batch-002",
            processor="coproc",
            target_version="2.0",
            node_ids=["N-101", "N-102"],
            status="completed",
            total_count=2,
            completed_count=1,
            failed_count=1,
            created_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            created_by="admin",
        )
        db_session.add(batch)
        db_session.commit()

        result = db_session.query(FirmwareUpdateBatch).filter_by(batch_id="batch-002").first()
        assert result is not None
        assert result.completed_count == 1
        assert result.failed_count == 1
        assert result.completed_at is not None
