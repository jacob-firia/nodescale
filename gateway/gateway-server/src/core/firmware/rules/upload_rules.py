# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure validation rules for firmware upload.

NO external dependencies (no database, no mesh, no API imports).
All functions are pure and testable without mocks.
"""

import hashlib

from src.core.firmware.constants import GBL_HEADER_MAGIC

__all__ = [
    "check_disk_space_sufficient",
    "check_firmware_count_within_limit",
    "check_path_within_root",
    "check_size_within_limits",
    "compute_sha256_hex",
    "files_are_identical",
    "validate_gbl_header",
    "validate_processor_supported",
]


def validate_gbl_header(first_bytes: bytes) -> bool:
    """Check if the first bytes match the GBL Header Tag magic."""
    if len(first_bytes) < len(GBL_HEADER_MAGIC):
        return False
    return first_bytes[: len(GBL_HEADER_MAGIC)] == GBL_HEADER_MAGIC


def validate_processor_supported(processor: str, supported: list[str]) -> bool:
    """Check if processor is in the supported list."""
    return processor in supported


def check_size_within_limits(size: int, *, min_bytes: int, max_bytes: int) -> bool:
    """Check if file size is within acceptable range."""
    return min_bytes <= size <= max_bytes


def check_disk_space_sufficient(*, available_bytes: int, file_size_bytes: int, margin_bytes: int) -> bool:
    """Check if there is enough disk space for the file plus safety margin."""
    return available_bytes >= file_size_bytes + margin_bytes


def check_firmware_count_within_limit(*, current_count: int, max_count: int) -> bool:
    """Check if adding one more firmware file would exceed the limit."""
    return current_count < max_count


def compute_sha256_hex(data: bytes) -> str:
    """Compute SHA-256 hash of bytes and return lowercase hex digest."""
    return hashlib.sha256(data).hexdigest()


def check_path_within_root(resolved_target: str, resolved_root: str) -> bool:
    """Check that the resolved target path is strictly inside the root directory."""
    root_prefix = resolved_root if resolved_root.endswith("/") else resolved_root + "/"
    return resolved_target.startswith(root_prefix)


def files_are_identical(hash_a: str, hash_b: str) -> bool:
    """Check if two files are identical by comparing their SHA-256 hashes."""
    return hash_a == hash_b
