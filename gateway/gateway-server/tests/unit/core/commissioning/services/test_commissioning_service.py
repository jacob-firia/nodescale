# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for CommissioningService DB queries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from tests._products import default_test_packs

if TYPE_CHECKING:
    from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.core.commissioning.use_cases.services.commissioning_service import CommissioningService
from src.infrastructure.database import Base, register_models
from src.infrastructure.persistence.models.node_models import NodeModel

pytestmark = pytest.mark.unit


@pytest.fixture
def db_session() -> Generator[Any, None, None]:
    register_models(default_test_packs())
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)  # noqa: N806
    session = Session()
    try:
        yield session
    finally:
        session.close()


def _add_node(
    db: Any,
    node_id: str,
    *,
    commissioned_at: datetime | None,
    commissioned_by: str | None = None,
) -> None:
    db.add(
        NodeModel(
            node_id=node_id,
            device_id=node_id.removeprefix("node-"),
            name=node_id,
            commissioned_at=commissioned_at,
            commissioned_by=commissioned_by,
        )
    )
    db.commit()


class TestGetRecentlyCommissioned:
    def test_returns_every_stamped_row_in_the_window(self, db_session: Any) -> None:
        """The SQL layer selects on the stamp; it cannot see the device.

        Whether a node is *still* in service is ``node.commissioned``,
        which lives on the device and reaches the gateway through the
        property-sync snapshot — nothing the ORM can join against. So this
        query deliberately returns every row stamped inside the window, and
        ``get_commissioning_summary`` applies ``get_commissioned`` to the
        result. Filtering here on a gateway-held flag is what let a device
        withdrawn since keep showing up as a recent success.
        """
        recent = datetime.now(UTC)
        _add_node(
            db_session,
            "node-AA:BB:CC:DD:EE:01",
            commissioned_at=recent,
            commissioned_by="web-user",
        )
        _add_node(
            db_session,
            "node-AA:BB:CC:DD:EE:02",
            commissioned_at=recent,
            commissioned_by="auto-demo",
        )

        svc = CommissioningService(db_session)
        result = svc.get_recently_commissioned()

        assert {wp.node_id for wp in result} == {
            "node-AA:BB:CC:DD:EE:01",
            "node-AA:BB:CC:DD:EE:02",
        }

    def test_excludes_rows_stamped_before_the_cutoff(self, db_session: Any) -> None:
        """The window is the one thing this query does decide."""
        _add_node(
            db_session,
            "node-AA:BB:CC:DD:EE:03",
            commissioned_at=datetime.now(UTC) - timedelta(days=30),
            commissioned_by="web-user",
        )
        _add_node(
            db_session,
            "node-AA:BB:CC:DD:EE:04",
            commissioned_at=datetime.now(UTC),
            commissioned_by="web-user",
        )

        svc = CommissioningService(db_session)
        result = svc.get_recently_commissioned(days=7)

        assert [wp.node_id for wp in result] == ["node-AA:BB:CC:DD:EE:04"]

    def test_skips_rows_that_were_never_stamped(self, db_session: Any) -> None:
        """A discovered-but-never-commissioned row has no stamp to sort on."""
        _add_node(db_session, "node-AA:BB:CC:DD:EE:05", commissioned_at=None)

        svc = CommissioningService(db_session)

        assert svc.get_recently_commissioned() == []
