# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Mock firmware provider for testing OTA updates.

Provides factory functions to create pre-configured InMemoryFirmwareProvider
instances with test firmware versions.

Usage:
    from src.testing.mock_firmware import create_mock_firmware_provider

    provider = create_mock_firmware_provider()
    assert provider.has_firmware("main", "1.0")
"""

from src.core.firmware.use_cases.firmware_provider import InMemoryFirmwareProvider


def create_mock_firmware_provider() -> InMemoryFirmwareProvider:
    """Create an InMemoryFirmwareProvider pre-configured with test versions.

    Pre-configured firmware versions:
    - main: 1.0, 1.1, 2.0
    - coproc: 1.0, 1.5

    Returns:
        InMemoryFirmwareProvider with test firmware versions registered
    """
    provider = InMemoryFirmwareProvider()

    # Main-processor firmware versions
    provider.add_version("main", "1.0", size_bytes=65536)
    provider.add_version("main", "1.1", size_bytes=66000)
    provider.add_version("main", "2.0", size_bytes=72000)

    # Coprocessor firmware versions
    provider.add_version("coproc", "1.0", size_bytes=65536)
    provider.add_version("coproc", "1.5", size_bytes=68000)

    return provider


def create_empty_firmware_provider() -> InMemoryFirmwareProvider:
    """Create an empty InMemoryFirmwareProvider for testing edge cases.

    Returns:
        InMemoryFirmwareProvider with no firmware versions registered
    """
    return InMemoryFirmwareProvider()
