# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Natural sort key for node ordering."""

import re
from typing import Union


def natural_sort_key(text: str) -> list[Union[str, int]]:
    """Convert a string to a sort key that handles natural number ordering.

    This ensures that "N-2" sorts before "N-10" by treating numeric
    portions as integers rather than strings.

    Example:
        "N-2"  -> ["wp-", 2]
        "N-10" -> ["wp-", 10]

    Args:
        text: The string to convert

    Returns:
        A list of string and integer parts for proper natural ordering
    """

    def convert(part: str) -> Union[str, int]:
        return int(part) if part.isdigit() else part.lower()

    return [convert(c) for c in re.split(r"(\d+)", text or "")]
