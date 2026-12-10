# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for firmware deletion rules."""

import pytest

from src.core.firmware.rules.delete_rules import is_firmware_in_active_rollout, is_firmware_replaced_by_active_rollout


@pytest.mark.unit
class TestIsFirmwareInActiveRollout:
    def test_no_active_rollouts_returns_false(self) -> None:
        assert is_firmware_in_active_rollout("main", "1.0", []) is False

    def test_matching_processor_and_version_returns_true(self) -> None:
        targets = [{"main": "1.0", "coproc": "2.0"}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is True

    def test_matching_processor_different_version_returns_false(self) -> None:
        targets = [{"main": "2.0"}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is False

    def test_different_processor_returns_false(self) -> None:
        targets = [{"coproc": "1.0"}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is False

    def test_multiple_rollouts_matches_second(self) -> None:
        targets = [{"main": "2.0"}, {"main": "1.0"}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is True

    def test_multiple_rollouts_none_match(self) -> None:
        targets = [{"main": "2.0"}, {"coproc": "3.0"}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is False

    def test_empty_targets_dict_returns_false(self) -> None:
        targets: list[dict[str, str]] = [{}]
        assert is_firmware_in_active_rollout("main", "1.0", targets) is False


@pytest.mark.unit
class TestIsFirmwareReplacedByActiveRollout:
    def test_none_replaced(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "1.0", []) is False

    def test_replaced_version_matches(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "1.0", [("main", "1.0")]) is True

    def test_float_spelling_matches(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "1.0", [("main", "1.00000001")]) is True

    def test_other_processor_does_not(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "1.0", [("coproc", "1.0")]) is False

    def test_other_version_does_not(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "1.0", [("main", "1.1")]) is False

    def test_non_numeric_versions_compare_as_text(self) -> None:
        assert is_firmware_replaced_by_active_rollout("main", "dev", [("main", "dev")]) is True
