# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The development launcher's site location is stored only where none is.

A gateway with no stored location reports "not set" and nothing fetches for
the site, so the mock gateway would start with no site data. The launcher stores an explicit
development location at startup instead, as a real stored setting — never
over a location someone set, and never when no development location is given.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.core.gateway.use_cases.services.gateway_defaults import seed_development_location
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

pytestmark = pytest.mark.unit


def _db(**row: object) -> Session:
    engine = create_engine("sqlite:///:memory:")
    GatewaySettingsModel.metadata.create_all(engine)  # test-local schema; Alembic owns the real one
    session = Session(engine)
    session.add(GatewaySettingsModel(id=1, **row))
    session.commit()
    return session


def _location(db: Session) -> tuple[float | None, float | None]:
    row = db.query(GatewaySettingsModel).one()
    return row.gateway_lat, row.gateway_lng


def test_a_site_with_no_location_stores_the_development_location() -> None:
    db = _db()
    seed_development_location(db, 40.5, -40.5)
    assert _location(db) == (40.5, -40.5)


def test_a_stored_location_is_never_replaced() -> None:
    db = _db(gateway_lat=44.0, gateway_lng=-105.0)
    seed_development_location(db, 40.5, -40.5)
    assert _location(db) == (44.0, -105.0)


@pytest.mark.parametrize(("lat", "lng"), [(None, None), (40.5, None), (None, -40.5)])
def test_no_development_location_stores_nothing(lat: float | None, lng: float | None) -> None:
    db = _db()
    seed_development_location(db, lat, lng)
    assert _location(db) == (None, None)
