# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for firmware configuration settings.

Guards the config-drift cleanup (#9): the nine dead ``FIRMWARE_*`` settings
were deleted because nothing in ``src/`` ever read them, and three of them
held values that silently disagreed with the real hardcoded rollout defaults.
Per-rollout timeouts/retries/concurrency come from ``CreateRolloutRequest``
and the dynamic ``FirmwareSettings`` JSON, not env vars.
"""

# Settings that must NOT exist on Settings (firmware settings are dynamic, not env vars).
DELETED_FIRMWARE_SETTINGS = [
    "FIRMWARE_MAX_CONCURRENT",
    "FIRMWARE_TRIGGER_TIMEOUT_SEC",
    "FIRMWARE_PROGRESS_TIMEOUT_SEC",
    "FIRMWARE_VERIFY_TIMEOUT_SEC",
    "FIRMWARE_STALL_TIMEOUT_SEC",
    "FIRMWARE_MAX_RETRIES",
    "FIRMWARE_BATCH_TIMEOUT_HOURS",
    "FIRMWARE_OFFLINE_RETRY_INTERVAL_SEC",
    "FIRMWARE_ALLOW_DOWNGRADE",
]

# Settings that are actually consumed in src/ and must remain.
KEPT_FIRMWARE_SETTINGS = {
    "FIRMWARE_TFTP_ROOT": "/srv/tftp",
    "FIRMWARE_MAX_UPLOAD_SIZE_MB": 50,
    "FIRMWARE_MAX_STORED_PER_PROCESSOR": 10,
    "FIRMWARE_MIN_DISK_MARGIN_MB": 50,
    # Relative, so a development server saves beside its database. A gateway
    # sets the data-volume path in the image and the device compose file.
    "FIRMWARE_SETTINGS_PATH": "firmware_settings.json",
}


class TestFirmwareConfig:
    """Tests for firmware configuration."""

    def test_dead_firmware_settings_are_removed(self) -> None:
        """The nine unused FIRMWARE_* settings must not exist on Settings."""
        from src.infrastructure.config import get_settings, reset_settings

        reset_settings()
        settings = get_settings()

        for name in DELETED_FIRMWARE_SETTINGS:
            assert not hasattr(settings, name), f"{name} was deleted in config-drift cleanup #9 but is still defined"

    def test_kept_firmware_settings_have_expected_defaults(self) -> None:
        """The five consumed FIRMWARE_* settings remain with their defaults."""
        from src.infrastructure.config import get_settings, reset_settings

        reset_settings()
        settings = get_settings()

        for name, expected in KEPT_FIRMWARE_SETTINGS.items():
            assert hasattr(settings, name), f"{name} must remain — it is consumed in src/"
            assert getattr(settings, name) == expected
