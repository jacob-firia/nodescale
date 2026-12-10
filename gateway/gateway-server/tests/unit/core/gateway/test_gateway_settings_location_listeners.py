# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GatewaySettingsService tells its listeners when the site location changes.

Both save routes for the location — the location field and the older
whole-settings save — must reach the same listeners, and only a change that
was actually committed may.
"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.core.gateway.use_cases.schemas.gateway_schemas import GatewaySettingsUpdateRequest
from src.core.gateway.use_cases.services.gateway_settings_service import (
    GatewaySettingsService,
    GatewaySettingsValidationError,
)
from src.core.gateway.use_cases.services.site_location_listeners import SiteLocationChange, SiteLocationListeners
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

pytestmark = pytest.mark.unit


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    GatewaySettingsModel.metadata.create_all(engine)  # test-local schema; Alembic owns the real one
    with Session(engine) as session:
        session.add(GatewaySettingsModel(id=1, gateway_lat=40.0, gateway_lng=-40.0))
        session.commit()
        yield session


@pytest.fixture
def heard() -> list[SiteLocationChange]:
    return []


@pytest.fixture
def svc(db: Session, heard: list[SiteLocationChange]) -> GatewaySettingsService:
    listeners = SiteLocationListeners()
    listeners.subscribe(heard.append)
    return GatewaySettingsService(db, location_listeners=listeners)


def _whole_settings(**fields: object) -> GatewaySettingsUpdateRequest:
    return GatewaySettingsUpdateRequest(**fields)


def test_saving_a_new_location_tells_the_listeners_old_and_new(svc, heard) -> None:
    svc.update_location(41.0, -41.0)

    assert heard == [SiteLocationChange(old_lat=40.0, old_lng=-40.0, lat=41.0, lng=-41.0)]


def test_saving_a_new_location_through_the_whole_settings_save_tells_the_listeners(svc, heard) -> None:
    svc.update_full(_whole_settings(gateway_lat=41.0, gateway_lng=-41.0))

    assert heard == [SiteLocationChange(old_lat=40.0, old_lng=-40.0, lat=41.0, lng=-41.0)]


def test_the_first_location_ever_stored_is_a_change_from_none(db, svc, heard) -> None:
    row = db.get(GatewaySettingsModel, 1)
    row.gateway_lat = None
    row.gateway_lng = None
    db.commit()

    svc.update_location(41.0, -41.0)

    assert heard == [SiteLocationChange(old_lat=None, old_lng=None, lat=41.0, lng=-41.0)]


def test_saving_the_location_already_stored_tells_no_one(svc, heard) -> None:
    svc.update_location(40.0, -40.0)
    svc.update_full(_whole_settings(gateway_lat=40.0, gateway_lng=-40.0))

    assert heard == []


def test_a_whole_settings_save_without_a_location_tells_no_one(svc, heard) -> None:
    svc.update_full(_whole_settings(site_name="North field"))

    assert heard == []


def test_a_rejected_location_tells_no_one(svc, heard) -> None:
    with pytest.raises(GatewaySettingsValidationError):
        svc.update_location(91.0, -41.0)

    assert heard == []


def test_the_listeners_hear_only_after_the_location_is_committed(db, heard) -> None:
    """A listener that reads the location back in its own session sees the new one."""
    seen_in_storage: list[tuple[float | None, float | None]] = []
    listeners = SiteLocationListeners()

    def read_back(_change: SiteLocationChange) -> None:
        with Session(db.get_bind()) as other:
            row = other.get(GatewaySettingsModel, 1)
            assert row is not None
            seen_in_storage.append((row.gateway_lat, row.gateway_lng))

    listeners.subscribe(read_back)
    GatewaySettingsService(db, location_listeners=listeners).update_location(41.0, -41.0)

    assert seen_in_storage == [(41.0, -41.0)]


def test_without_listeners_a_location_save_still_works(db) -> None:
    GatewaySettingsService(db).update_location(41.0, -41.0)

    assert db.get(GatewaySettingsModel, 1).gateway_lat == 41.0


def test_a_failing_listener_neither_fails_the_save_nor_silences_the_others(db, heard) -> None:
    listeners = SiteLocationListeners()

    def broken(_change: SiteLocationChange) -> None:
        raise RuntimeError("listener bug")

    listeners.subscribe(broken)
    listeners.subscribe(heard.append)

    GatewaySettingsService(db, location_listeners=listeners).update_location(41.0, -41.0)

    assert db.get(GatewaySettingsModel, 1).gateway_lat == 41.0
    assert len(heard) == 1


def test_an_unsubscribed_listener_hears_nothing(db, heard) -> None:
    listeners = SiteLocationListeners()
    unsubscribe = listeners.subscribe(heard.append)
    unsubscribe()

    GatewaySettingsService(db, location_listeners=listeners).update_location(41.0, -41.0)

    assert heard == []
