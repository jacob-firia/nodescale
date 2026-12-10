# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for GatewaySettingsService.update_display_units and the display units a pack adds."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.core.gateway.display_units import DisplayUnitSetting
from src.core.gateway.use_cases.services.gateway_settings_service import (
    GatewaySettingsService,
    GatewaySettingsValidationError,
)
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    GatewaySettingsModel.metadata.create_all(engine)  # test-local schema; Alembic owns the real one
    with Session(engine) as session:
        session.add(GatewaySettingsModel(id=1))
        session.commit()
        yield session


class _Stored:
    """A pack unit's storage, outside the core's columns."""

    def __init__(self, value: str | None = None) -> None:
        self.value = value

    def load(self, _db: Session) -> str | None:
        return self.value

    def save(self, _db: Session, value: str) -> None:
        self.value = value


def _pressure(stored: _Stored) -> DisplayUnitSetting:
    return DisplayUnitSetting(
        field="pressure_unit", choices=("kpa", "psi"), default="kpa", load=stored.load, save=stored.save
    )


def test_update_display_units_persists_the_core_units(db):
    svc = GatewaySettingsService(db)
    svc.update_display_units("F", "ft")
    row = db.get(GatewaySettingsModel, 1)
    assert (row.temperature_unit, row.length_unit) == ("F", "ft")


def test_a_pack_unit_is_saved_with_the_core_units(db):
    stored = _Stored()
    svc = GatewaySettingsService(db)
    svc.update_display_units("F", "ft", pack_units=(_pressure(stored),), pack_values={"pressure_unit": "psi"})
    assert stored.value == "psi"
    assert svc.get_pack_display_units((_pressure(stored),)) == {"pressure_unit": "psi"}


def test_a_pack_unit_reads_its_default_when_none_or_an_unknown_one_is_stored(db):
    svc = GatewaySettingsService(db)
    assert svc.get_pack_display_units((_pressure(_Stored()),)) == {"pressure_unit": "kpa"}
    assert svc.get_pack_display_units((_pressure(_Stored("bar")),)) == {"pressure_unit": "kpa"}


@pytest.mark.parametrize(
    ("temp", "length", "pressure"),
    [("K", "m", "kpa"), ("C", "yards", "kpa"), ("C", "m", "bar")],
)
def test_update_display_units_rejects_unknown_units(db, temp, length, pressure):
    stored = _Stored("kpa")
    svc = GatewaySettingsService(db)
    with pytest.raises(GatewaySettingsValidationError):
        svc.update_display_units(temp, length, pack_units=(_pressure(stored),), pack_values={"pressure_unit": pressure})
    row = db.get(GatewaySettingsModel, 1)
    assert row.temperature_unit == "C"  # nothing partially applied
    assert stored.value == "kpa"


def test_a_value_for_no_pack_unit_is_refused(db):
    svc = GatewaySettingsService(db)
    with pytest.raises(GatewaySettingsValidationError, match="pressure_unit"):
        svc.update_display_units("C", "m", pack_values={"pressure_unit": "psi"})


def test_a_default_outside_the_choices_is_refused():
    with pytest.raises(ValueError, match="default"):
        DisplayUnitSetting(
            field="pressure_unit", choices=("kpa",), default="psi", load=lambda _: None, save=lambda *_: None
        )
