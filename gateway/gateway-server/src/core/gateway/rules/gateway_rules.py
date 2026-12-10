# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway feature pure business logic.

This module contains pure functions with NO external imports
(except standard library). These are easy to test without mocks.
"""

from typing import Optional

# IANA timezone list subset for validation (pytz not imported here)
# The full validation happens in service.py with pytz
COMMON_TIMEZONES = frozenset(
    [
        "UTC",
        "America/New_York",
        "America/Los_Angeles",
        "America/Chicago",
        "America/Denver",
        "America/Phoenix",
        "America/Anchorage",
        "America/Honolulu",
        "Europe/London",
        "Europe/Paris",
        "Europe/Berlin",
        "Asia/Tokyo",
        "Asia/Shanghai",
        "Asia/Singapore",
        "Australia/Sydney",
    ]
)


def validate_latitude(lat: float) -> tuple[bool, Optional[str]]:
    """Validate latitude is within valid range.

    Args:
        lat: Latitude value to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(lat, int | float):
        return False, f"Latitude must be a number, got {type(lat).__name__}"
    if not -90 <= lat <= 90:
        return False, f"Latitude must be between -90 and 90, got {lat}"
    return True, None


def validate_longitude(lng: float) -> tuple[bool, Optional[str]]:
    """Validate longitude is within valid range.

    Args:
        lng: Longitude value to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(lng, int | float):
        return False, f"Longitude must be a number, got {type(lng).__name__}"
    if not -180 <= lng <= 180:
        return False, f"Longitude must be between -180 and 180, got {lng}"
    return True, None


def validate_coordinates(lat: float, lng: float) -> tuple[bool, Optional[str]]:
    """Validate latitude and longitude ranges.

    Args:
        lat: Latitude value
        lng: Longitude value

    Returns:
        Tuple of (is_valid, error_message)
    """
    valid, error = validate_latitude(lat)
    if not valid:
        return valid, error

    return validate_longitude(lng)


def is_timezone_format_valid(timezone_str: str) -> bool:
    """Check if timezone string has valid format (not full IANA validation).

    For full IANA validation, use pytz in the service layer.

    Args:
        timezone_str: Timezone string to check

    Returns:
        True if format looks valid (non-empty, reasonable length)
    """
    if not timezone_str:
        return False
    if not isinstance(timezone_str, str):
        return False
    # Basic format checks - full validation uses pytz
    return not (len(timezone_str) < 2 or len(timezone_str) > 64)


def is_common_timezone(timezone_str: str) -> bool:
    """Check if timezone is in the common timezones list.

    For full IANA validation, use pytz in the service layer.

    Args:
        timezone_str: Timezone string to check

    Returns:
        True if in common timezones set
    """
    return timezone_str in COMMON_TIMEZONES


def calculate_uptime_seconds(start_timestamp: float, current_timestamp: float) -> float:
    """Calculate uptime in seconds.

    Args:
        start_timestamp: Unix timestamp when gateway started
        current_timestamp: Current Unix timestamp

    Returns:
        Uptime in seconds (non-negative)
    """
    uptime = current_timestamp - start_timestamp
    return max(0.0, uptime)
