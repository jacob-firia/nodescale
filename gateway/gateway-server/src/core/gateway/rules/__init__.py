# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway rules — pure validation and computation functions for timezone, coordinates, and uptime."""

from .gateway_rules import COMMON_TIMEZONES as COMMON_TIMEZONES
from .gateway_rules import calculate_uptime_seconds as calculate_uptime_seconds
from .gateway_rules import is_common_timezone as is_common_timezone
from .gateway_rules import is_timezone_format_valid as is_timezone_format_valid
from .gateway_rules import validate_coordinates as validate_coordinates
from .gateway_rules import validate_latitude as validate_latitude
from .gateway_rules import validate_longitude as validate_longitude
