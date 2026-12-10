# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for GeoPosition frozen dataclass."""

from dataclasses import FrozenInstanceError

import pytest

from src.core.devices import GeoPosition

pytestmark = pytest.mark.unit


class TestGeoPosition:
    """Tests for GeoPosition frozen dataclass."""

    def test_creates_valid_position(self) -> None:
        pos = GeoPosition(lat=33.4484, lng=-112.0740)
        assert pos.lat == 33.4484
        assert pos.lng == -112.0740

    def test_is_frozen(self) -> None:
        pos = GeoPosition(lat=33.4484, lng=-112.0740)
        with pytest.raises(FrozenInstanceError):
            pos.lat = 0.0  # type: ignore[misc]

    def test_is_frozen_lng(self) -> None:
        pos = GeoPosition(lat=33.4484, lng=-112.0740)
        with pytest.raises(FrozenInstanceError):
            pos.lng = 0.0  # type: ignore[misc]
