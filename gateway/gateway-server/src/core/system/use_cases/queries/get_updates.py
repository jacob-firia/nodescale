# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Get available system updates query."""

from __future__ import annotations

from typing import Any

from src.core.system.rules import filter_valid_tags, is_newer_version, sort_versions_descending


def get_available_updates(
    current_version: str,
    raw_tags: list[str],
    version_schema: Any,
) -> tuple[list[Any], bool]:
    """Build a list of available versions from raw registry tags.

    Args:
        current_version: The currently running software version.
        raw_tags: Raw version tag strings from the registry.
        version_schema: Callable/class to construct per-version objects;
                        called as version_schema(version, is_current, is_newer).

    Returns:
        Tuple of (available_versions, update_available).
    """
    valid_tags = filter_valid_tags(raw_tags)
    sorted_versions = sort_versions_descending(valid_tags)
    available = [
        version_schema(
            version=v,
            is_current=(v == current_version),
            is_newer=is_newer_version(v, current=current_version),
        )
        for v in sorted_versions
    ]
    update_available = any(v.is_newer for v in available)
    return available, update_available
