# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Error severity levels for the observability domain."""

from enum import IntEnum


class Severity(IntEnum):
    """Error severity levels, ordered by impact."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4
