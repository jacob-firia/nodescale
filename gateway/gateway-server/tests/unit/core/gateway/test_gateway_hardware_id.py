# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for hardware-based gateway identification."""

from unittest.mock import patch

from src.infrastructure.providers.gateway.hardware_id import get_gateway_serial, get_hardware_id


class TestGetHardwareId:
    """Tests for get_hardware_id function."""

    def test_returns_raw_machine_id(self) -> None:
        """Hardware ID is the raw machine-id value."""
        with patch("src.infrastructure.providers.gateway.hardware_id.machineid") as mock_machineid:
            mock_machineid.id.return_value = "243ddf2e0fe7424abf3e99245423e7e8"

            hardware_id = get_hardware_id()

            assert hardware_id == "243ddf2e0fe7424abf3e99245423e7e8"

    def test_is_deterministic(self) -> None:
        """Same machine returns same hardware ID."""
        with patch("src.infrastructure.providers.gateway.hardware_id.machineid") as mock_machineid:
            mock_machineid.id.return_value = "test-machine-id"

            id1 = get_hardware_id()
            id2 = get_hardware_id()

            assert id1 == id2


class TestGetGatewaySerial:
    """Tests for get_gateway_serial function."""

    def test_returns_dev_override_when_provided(self) -> None:
        """Dev override takes precedence over hardware ID."""
        serial = get_gateway_serial(dev_override="MY-DEV-GATEWAY")

        assert serial == "MY-DEV-GATEWAY"

    def test_returns_hardware_id_when_no_override(self) -> None:
        """Hardware ID used when no dev override."""
        with patch("src.infrastructure.providers.gateway.hardware_id.get_hardware_id") as mock_hw:
            mock_hw.return_value = "243ddf2e0fe7424abf3e99245423e7e8"

            serial = get_gateway_serial(dev_override=None)

            assert serial == "243ddf2e0fe7424abf3e99245423e7e8"
            mock_hw.assert_called_once()

    def test_empty_string_override_uses_hardware_id(self) -> None:
        """Empty string override is treated as no override."""
        with patch("src.infrastructure.providers.gateway.hardware_id.get_hardware_id") as mock_hw:
            mock_hw.return_value = "243ddf2e0fe7424abf3e99245423e7e8"

            serial = get_gateway_serial(dev_override="")

            assert serial == "243ddf2e0fe7424abf3e99245423e7e8"

    def test_whitespace_override_is_used(self) -> None:
        """Non-empty whitespace string is used as override."""
        serial = get_gateway_serial(dev_override="  ")

        assert serial == "  "

    def test_default_arg_uses_hardware_id(self) -> None:
        """No argument defaults to hardware ID."""
        with patch("src.infrastructure.providers.gateway.hardware_id.get_hardware_id") as mock_hw:
            mock_hw.return_value = "243ddf2e0fe7424abf3e99245423e7e8"

            serial = get_gateway_serial()

            assert serial == "243ddf2e0fe7424abf3e99245423e7e8"
