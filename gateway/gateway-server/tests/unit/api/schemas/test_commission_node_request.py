# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Guard: CommissionNodeRequest ignores the lat/lng an older console sends."""

from __future__ import annotations

import pytest

from src.api.schemas.node_requests import CommissionNodeRequest

pytestmark = pytest.mark.unit


def test_ignores_lat_lng_extras() -> None:
    """A console from before the position left this request still sends lat/lng.

    The request model must drop them, not answer 422.
    """
    model = CommissionNodeRequest.model_validate({"deviceName": "Sensor A", "lat": 40.0, "lng": -105.0})
    assert model.device_name == "Sensor A"
    assert not hasattr(model, "lat")
    assert not hasattr(model, "lng")


def test_no_lat_lng_fields_declared() -> None:
    """lat/lng are not part of the model schema."""
    assert "lat" not in CommissionNodeRequest.model_fields
    assert "lng" not in CommissionNodeRequest.model_fields
