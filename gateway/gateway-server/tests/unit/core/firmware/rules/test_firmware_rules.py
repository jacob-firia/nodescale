# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for firmware update business logic (pure functions)."""


class TestFirmwareBusinessLogic:
    """Tests for pure business logic functions."""

    def test_should_trigger_update_online_node(self) -> None:
        """Test update should trigger for online node with different version."""
        from src.core.firmware.rules.firmware_rules import should_trigger_update

        result = should_trigger_update(
            current_version="1.0",
            target_version="1.1",
            is_online=True,
            allow_downgrade=True,
        )
        assert result is True

    def test_should_not_trigger_update_same_version(self) -> None:
        """Test update should not trigger if already at target version."""
        from src.core.firmware.rules.firmware_rules import should_trigger_update

        result = should_trigger_update(
            current_version="1.1",
            target_version="1.1",
            is_online=True,
            allow_downgrade=True,
        )
        assert result is False

    def test_should_not_trigger_update_offline(self) -> None:
        """Test update should not trigger for offline node."""
        from src.core.firmware.rules.firmware_rules import should_trigger_update

        result = should_trigger_update(
            current_version="1.0",
            target_version="1.1",
            is_online=False,
            allow_downgrade=True,
        )
        assert result is False

    def test_should_not_trigger_downgrade_when_disabled(self) -> None:
        """Test downgrade blocked when allow_downgrade is False."""
        from src.core.firmware.rules.firmware_rules import should_trigger_update

        result = should_trigger_update(
            current_version="1.1",
            target_version="1.0",
            is_online=True,
            allow_downgrade=False,
        )
        assert result is False

    def test_compare_versions(self) -> None:
        """Test firmware version comparison."""
        from src.core.firmware.rules.firmware_rules import compare_versions

        assert compare_versions("1.0", "1.1") < 0  # 1.0 < 1.1
        assert compare_versions("1.1", "1.0") > 0  # 1.1 > 1.0
        assert compare_versions("1.0", "1.0") == 0  # equal
        assert compare_versions("2.0", "1.9") > 0  # 2.0 > 1.9

    def test_compare_versions_different_segment_lengths(self) -> None:
        """Test version comparison with different segment lengths."""
        from src.core.firmware.rules.firmware_rules import compare_versions

        assert compare_versions("1.0", "1.0.0") == 0  # 1.0 == 1.0.0
        assert compare_versions("1.0.0", "1.0") == 0  # 1.0.0 == 1.0
        assert compare_versions("1.0", "1.0.1") < 0  # 1.0 < 1.0.1
        assert compare_versions("1.0.1", "1.0") > 0  # 1.0.1 > 1.0
        assert compare_versions("2", "1.9.9") > 0  # 2 > 1.9.9
        assert compare_versions("1.9.9", "2") < 0  # 1.9.9 < 2


class TestVersionMatches:
    """Tests for version_matches() using string-based comparison."""

    def test_exact_match(self) -> None:
        """Test exact version match returns True."""
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(1.1, 1.1) is True

    def test_none_returns_false(self) -> None:
        """Test None version returns False."""
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(None, 1.0) is False

    def test_different_versions(self) -> None:
        """Test different versions return False."""
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(1.0, 2.0) is False

    def test_trailing_zeros_are_equal(self) -> None:
        """Test that 1.10 and 1.1 are treated as equal."""
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(1.10, 1.1) is True

    def test_close_but_different(self) -> None:
        """Test that close but different versions are not equal.

        Old float tolerance (0.01) would have matched 1.005 and 1.0.
        String comparison correctly distinguishes them.
        """
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(1.005, 1.0) is False

    def test_integer_versions(self) -> None:
        """Test integer versions (e.g. 2.0 == 2.0)."""
        from src.core.firmware.rules.firmware_rules import version_matches

        assert version_matches(2.0, 2.0) is True


# --- has_real_firmware_activity tests ---


class TestHasRealFirmwareActivity:
    """Tests for has_real_firmware_activity() pure rule."""

    def test_real_activity_when_progress_above_zero(self) -> None:
        from src.core.firmware.rules.firmware_rules import has_real_firmware_activity

        assert has_real_firmware_activity(progress=25, current_version=1.0, target_version=2.0) is True

    def test_real_activity_when_version_matches_target(self) -> None:
        from src.core.firmware.rules.firmware_rules import has_real_firmware_activity

        assert has_real_firmware_activity(progress=0, current_version=2.0, target_version=2.0) is True

    def test_no_real_activity_when_progress_zero_and_version_mismatch(self) -> None:
        from src.core.firmware.rules.firmware_rules import has_real_firmware_activity

        assert has_real_firmware_activity(progress=0, current_version=1.0, target_version=2.0) is False

    def test_no_real_activity_when_current_version_none(self) -> None:
        from src.core.firmware.rules.firmware_rules import has_real_firmware_activity

        assert has_real_firmware_activity(progress=0, current_version=None, target_version=2.0) is False

    def test_real_activity_when_in_bootloader_sentinel(self) -> None:
        """A processor sitting in the bootloader (fwCoprocCur == -101.0) has genuinely
        started DFU, even at 0% — it counts as activity so the wedge watchdog arms
        (and so the ack block stamps progress for it, unlike a bare stall)."""
        from src.core.firmware.constants import BOOTLOADER_VERSION_SENTINEL
        from src.core.firmware.rules.firmware_rules import has_real_firmware_activity

        assert (
            has_real_firmware_activity(progress=0, current_version=BOOTLOADER_VERSION_SENTINEL, target_version=2.0)
            is True
        )
