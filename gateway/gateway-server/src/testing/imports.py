# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Ask whether a module can be imported, without importing it."""

from __future__ import annotations

import importlib.util


def importable(name: str) -> bool:
    """True when ``name`` can be imported here.

    ``importlib.util.find_spec`` raises when a parent package is missing (a
    tree with no ``packages`` at all, not just no one pack in it); that is
    an answer, not an error.
    """
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False
