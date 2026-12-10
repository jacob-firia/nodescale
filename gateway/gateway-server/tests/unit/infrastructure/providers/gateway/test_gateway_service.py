# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for gateway service."""

from src.core.gateway.use_cases.services.gateway_service import GatewayConfig, GatewayConfigService


class TestGatewayConfigService:
    """Test GatewayConfigService."""

    def test_validate_timezone_valid(self) -> None:
        """Valid timezone returns True."""
        assert GatewayConfigService.validate_timezone("America/New_York") is True
        assert GatewayConfigService.validate_timezone("UTC") is True
        assert GatewayConfigService.validate_timezone("Europe/London") is True

    def test_validate_timezone_invalid(self) -> None:
        """Invalid timezone returns False."""
        assert GatewayConfigService.validate_timezone("Invalid/Zone") is False
        assert GatewayConfigService.validate_timezone("") is False
        assert GatewayConfigService.validate_timezone(None) is False

    def test_validate_coordinates_valid(self) -> None:
        """Valid coordinates return (True, None)."""
        valid, error = GatewayConfigService.validate_coordinates(45.0, -90.0)
        assert valid is True
        assert error is None

    def test_validate_coordinates_invalid_lat(self) -> None:
        """Invalid latitude returns error."""
        valid, error = GatewayConfigService.validate_coordinates(91.0, 0.0)
        assert valid is False
        assert error is not None
        assert "Latitude" in error

    def test_validate_coordinates_invalid_lng(self) -> None:
        """Invalid longitude returns error."""
        valid, error = GatewayConfigService.validate_coordinates(0.0, 181.0)
        assert valid is False
        assert error is not None
        assert "Longitude" in error

    def test_validate_coordinates_invalid_type_lat(self) -> None:
        """Non-numeric latitude returns type error."""
        valid, error = GatewayConfigService.validate_coordinates("abc", 0.0)
        assert valid is False
        assert error is not None
        assert "must be a number" in error
        assert "str" in error

    def test_validate_coordinates_invalid_type_lng(self) -> None:
        """Non-numeric longitude returns type error."""
        valid, error = GatewayConfigService.validate_coordinates(0.0, "invalid")
        assert valid is False
        assert error is not None
        assert "must be a number" in error
        assert "str" in error

    def test_merge_with_defaults_uses_stored(self) -> None:
        """Stored values take precedence over defaults."""
        defaults = GatewayConfig(lat=0.0, lng=0.0, timezone="UTC", site_name="Default")
        result = GatewayConfigService.merge_with_defaults(
            stored_lat=45.0,
            stored_lng=-90.0,
            stored_tz="America/Chicago",
            stored_site_name="My Site",
            defaults=defaults,
        )

        assert result.lat == 45.0
        assert result.lng == -90.0
        assert result.timezone == "America/Chicago"
        assert result.site_name == "My Site"

    def test_merge_with_defaults_uses_defaults_when_none(self) -> None:
        """Defaults used when stored values are None."""
        defaults = GatewayConfig(lat=10.0, lng=20.0, timezone="UTC", site_name="Default")
        result = GatewayConfigService.merge_with_defaults(
            stored_lat=None,
            stored_lng=None,
            stored_tz=None,
            stored_site_name=None,
            defaults=defaults,
        )

        assert result.lat == 10.0
        assert result.lng == 20.0
        assert result.timezone == "UTC"
        assert result.site_name == "Default"
