# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure version comparison rules. No I/O, no external deps."""

import re
from typing import Optional

_SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def parse_semver(tag: str) -> Optional[tuple[int, int, int]]:
    """Parse a semver string into (major, minor, patch).

    Returns None if the string is not a valid semver (no prerelease support).
    Accepts optional 'v' prefix.
    """
    match = _SEMVER_RE.match(tag)
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def compare_versions(a: str, b: str) -> int:
    """Compare two semver strings.

    Returns positive if a > b, negative if a < b, 0 if equal.
    Both must be valid semver strings.
    """
    pa = parse_semver(a)
    pb = parse_semver(b)
    if pa is None or pb is None:
        raise ValueError(f"Invalid semver: {a!r} or {b!r}")
    if pa > pb:
        return 1
    if pa < pb:
        return -1
    return 0


def is_newer_version(candidate: str, *, current: str) -> bool:
    """Check if candidate version is newer than current."""
    return compare_versions(candidate, current) > 0


def filter_valid_tags(tags: list[str]) -> list[str]:
    """Filter a list of Docker image tags to only valid semver tags."""
    return [t for t in tags if parse_semver(t) is not None]


def sort_versions_descending(versions: list[str]) -> list[str]:
    """Sort semver version strings newest-first."""
    return sorted(versions, key=lambda v: parse_semver(v) or (0, 0, 0), reverse=True)
