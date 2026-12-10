# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A write refused for leaving the range or the choices its spec gives the property.

A property's spec hints (compiled from a fragment's spec file, or learned from an
application bundle's ``spec.cbor``) may give the values an operator may enter: a
``min``, a ``max``, or an ``enum`` of labelled values. The console already keeps its
inputs inside them; this rule makes the gateway hold every writer to them (an
agent, a dashboard, a script), so a bad value fails at once with the range named,
instead of being sent to the node on every poll.

Only numbers are checked. A boolean's two values are the type check's business,
so a hinted boolean (``node.commissioned``) writes exactly as before, and a
property without hints is never checked.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from src.mesh import PropType

__all__ = ["hint_refusal", "prop_hints"]

_NUMERIC = frozenset(
    {PropType.UINT8, PropType.UINT16, PropType.UINT32, PropType.INT32, PropType.UINT64, PropType.INT64, PropType.FLOAT}
)


def prop_hints(set_hints: Mapping[str, Any] | None, key: int) -> Mapping[str, Any] | None:
    """One property's hints from its set's (``{"props": {"<key>": {...}}}``), or None."""
    props = (set_hints or {}).get("props")
    hints = props.get(str(key)) if isinstance(props, Mapping) else None
    return hints if isinstance(hints, Mapping) else None


def _number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def hint_refusal(value: Any, prop_type: int, hints: Mapping[str, Any] | None) -> str | None:
    """Why ``value`` may not be written to a property with these hints, or None when it may."""
    if not hints or PropType(prop_type) not in _NUMERIC or isinstance(value, bool):
        return None
    if not isinstance(value, int | float):
        return None  # the type check refuses it
    choices = hints.get("enum")
    if isinstance(choices, Mapping) and choices:
        if not (float(value).is_integer() and str(int(value)) in choices):
            listed = ", ".join(f"{k} ({label})" for k, label in choices.items())
            return f"must be one of {listed}"
        return None
    low, high = hints.get("min"), hints.get("max")
    low = low if isinstance(low, int | float) and not isinstance(low, bool) else None
    high = high if isinstance(high, int | float) and not isinstance(high, bool) else None
    if low is not None and high is not None and not low <= value <= high:
        return f"must be between {_number(low)} and {_number(high)}"
    if low is not None and high is None and value < low:
        return f"must be at least {_number(low)}"
    if high is not None and low is None and value > high:
        return f"must be at most {_number(high)}"
    return None
