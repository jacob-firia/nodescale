# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for firmware upload validation rules.

All functions under test are pure (no I/O, no external deps).
"""

import hashlib

import pytest

from src.core.firmware.constants import GBL_HEADER_MAGIC
from src.core.firmware.rules.upload_rules import (
    check_disk_space_sufficient,
    check_firmware_count_within_limit,
    check_path_within_root,
    check_size_within_limits,
    compute_sha256_hex,
    files_are_identical,
    validate_gbl_header,
    validate_processor_supported,
)


@pytest.mark.unit
class TestValidateGblHeader:
    def test_valid_gbl_header(self) -> None:
        header = GBL_HEADER_MAGIC + b"\x00" * 28
        assert validate_gbl_header(header) is True

    def test_invalid_header_wrong_magic(self) -> None:
        header = b"\x00\x00\x00\x00" + b"\x00" * 28
        assert validate_gbl_header(header) is False

    def test_header_too_short(self) -> None:
        assert validate_gbl_header(b"\xeb\x17") is False

    def test_empty_header(self) -> None:
        assert validate_gbl_header(b"") is False

    def test_exact_four_bytes_valid(self) -> None:
        assert validate_gbl_header(GBL_HEADER_MAGIC) is True


SUPPORTED_PROCESSORS = ["main", "coproc", "app"]


@pytest.mark.unit
class TestValidateProcessorSupported:
    def test_main_is_supported(self) -> None:
        assert validate_processor_supported("main", SUPPORTED_PROCESSORS) is True

    def test_coproc_is_supported(self) -> None:
        assert validate_processor_supported("coproc", SUPPORTED_PROCESSORS) is True

    def test_unknown_processor_rejected(self) -> None:
        assert validate_processor_supported("banana", SUPPORTED_PROCESSORS) is False

    def test_empty_string_rejected(self) -> None:
        assert validate_processor_supported("", SUPPORTED_PROCESSORS) is False

    def test_case_sensitive(self) -> None:
        assert validate_processor_supported("MAIN", SUPPORTED_PROCESSORS) is False


@pytest.mark.unit
class TestCheckSizeWithinLimits:
    def test_valid_size(self) -> None:
        assert check_size_within_limits(65536, min_bytes=32, max_bytes=50 * 1024 * 1024) is True

    def test_below_minimum(self) -> None:
        assert check_size_within_limits(10, min_bytes=32, max_bytes=50 * 1024 * 1024) is False

    def test_above_maximum(self) -> None:
        assert check_size_within_limits(2048, min_bytes=32, max_bytes=1024) is False

    def test_exact_minimum(self) -> None:
        assert check_size_within_limits(32, min_bytes=32, max_bytes=1024) is True

    def test_exact_maximum(self) -> None:
        assert check_size_within_limits(1024, min_bytes=32, max_bytes=1024) is True

    def test_zero_size_rejected(self) -> None:
        assert check_size_within_limits(0, min_bytes=32, max_bytes=1024) is False


@pytest.mark.unit
class TestCheckDiskSpace:
    def test_sufficient_space(self) -> None:
        assert (
            check_disk_space_sufficient(
                available_bytes=200 * 1024 * 1024,
                file_size_bytes=10 * 1024 * 1024,
                margin_bytes=50 * 1024 * 1024,
            )
            is True
        )

    def test_insufficient_space(self) -> None:
        assert (
            check_disk_space_sufficient(
                available_bytes=30 * 1024 * 1024,
                file_size_bytes=10 * 1024 * 1024,
                margin_bytes=50 * 1024 * 1024,
            )
            is False
        )

    def test_exact_threshold(self) -> None:
        assert check_disk_space_sufficient(available_bytes=60, file_size_bytes=10, margin_bytes=50) is True

    def test_one_byte_short(self) -> None:
        assert check_disk_space_sufficient(available_bytes=59, file_size_bytes=10, margin_bytes=50) is False


@pytest.mark.unit
class TestCheckFirmwareCount:
    def test_under_limit(self) -> None:
        assert check_firmware_count_within_limit(current_count=3, max_count=10) is True

    def test_at_limit(self) -> None:
        assert check_firmware_count_within_limit(current_count=10, max_count=10) is False

    def test_over_limit(self) -> None:
        assert check_firmware_count_within_limit(current_count=15, max_count=10) is False

    def test_zero_count(self) -> None:
        assert check_firmware_count_within_limit(current_count=0, max_count=10) is True


@pytest.mark.unit
class TestComputeSha256:
    def test_known_hash(self) -> None:
        data = b"hello world"
        expected = hashlib.sha256(data).hexdigest()
        assert compute_sha256_hex(data) == expected

    def test_empty_bytes(self) -> None:
        expected = hashlib.sha256(b"").hexdigest()
        assert compute_sha256_hex(b"") == expected

    def test_returns_lowercase_hex(self) -> None:
        result = compute_sha256_hex(b"test")
        assert result == result.lower()
        assert len(result) == 64


@pytest.mark.unit
class TestCheckPathWithinRoot:
    def test_child_path_is_safe(self) -> None:
        assert check_path_within_root("/srv/tftp/main-v1_0.gbl", "/srv/tftp") is True

    def test_traversal_path_rejected(self) -> None:
        assert check_path_within_root("/srv/main-v1_0.gbl", "/srv/tftp") is False

    def test_completely_outside_rejected(self) -> None:
        assert check_path_within_root("/etc/passwd", "/srv/tftp") is False

    def test_root_itself_rejected(self) -> None:
        assert check_path_within_root("/srv/tftp", "/srv/tftp") is False

    def test_tricky_prefix_rejected(self) -> None:
        assert check_path_within_root("/srv/tftp-evil/file.gbl", "/srv/tftp") is False


@pytest.mark.unit
class TestFilesAreIdentical:
    def test_same_hash(self) -> None:
        h = hashlib.sha256(b"test").hexdigest()
        assert files_are_identical(h, h) is True

    def test_different_hash(self) -> None:
        h1 = hashlib.sha256(b"test1").hexdigest()
        h2 = hashlib.sha256(b"test2").hexdigest()
        assert files_are_identical(h1, h2) is False
