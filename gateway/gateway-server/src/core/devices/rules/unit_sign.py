# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Properties that take a direction, +1 or -1, and nothing else.

A direction is a sign, not a quantity. A pack whose node takes one as a FLOAT
on the wire registers it here: the type check alone admits any number, and
firmware that reads a value near zero as a direction can move to one fixed
side whatever it is asked. ``validate_properties`` refuses any other value.

This module imports nothing from the framework, so a pack can register its
properties at import, before anything reads the data model.
"""

from __future__ import annotations

from typing import Any

UNIT_SIGN_MESSAGE = "must be +1 or -1"

_unit_sign_properties: set[tuple[str, str]] = set()


def register_unit_sign_property(feature_set: str, prop_name: str) -> None:
    """Hold writes of ``feature_set.prop_name`` to +1 or -1.

    A pack registers its sign properties once, at import; registering one
    twice registers it once.
    """
    _unit_sign_properties.add((feature_set, prop_name))


def is_unit_sign_property(feature_set: str, prop_name: str) -> bool:
    """Whether a pack registered ``feature_set.prop_name`` as a direction."""
    return (feature_set, prop_name) in _unit_sign_properties


def is_unit_sign(value: Any) -> bool:
    """Whether *value* is one of the two directions, +1 or -1."""
    return not isinstance(value, bool) and value in (1, -1)
