# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Query parameters built from the registered kinds' flags.

A pack's kind with a ``KindFlag`` gets a boolean filter on the device, alarm
and dashboard lists (``is<Kind>``: the flag's ``alias``, the camel-case form of
its field), and the device list gets one single-select ``deviceType`` filter
over the flagged kinds' short names. The kinds are read when a route is built, so
these routes are built at the composition root, after the packs' kinds are
registered, and a product serves only its own kinds' filters.

FastAPI reads an endpoint's parameters from its signature. ``kind_filter_params``
gives the endpoint a signature with the kinds' parameters inserted where the
route lists them; the endpoint takes them as ``**kind_filter_values`` and reads
them with ``read_kind_filters``.
"""

from __future__ import annotations

import inspect
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Optional, TypeVar, cast

from fastapi import Query

from src.core.devices.rules.device_classification import flagged_kinds

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

F = TypeVar("F", bound="Callable[..., Any]")

DEVICE_TYPE = "device_type"
_LITERAL: Any = Literal
_COUNT_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def role_filter_description(*, contrast: bool = False) -> str:
    """The ``role`` filter's description.

    With ``contrast``, it also sets the filter apart from the kind filters,
    when the product has any.
    """
    text = (
        "Filter: device carries this capability role, one a pack names for the "
        "feature sets it reports. Prefix with `!` to negate (`role=!<role>` selects "
        "every device that does not carry it)."
    )
    if contrast and any(kind.flag is not None for kind in flagged_kinds()):
        text += (
            " Additive to the `is*` booleans above, and not the same question: a role is a "
            "capability a device may hold alongside others, while each boolean reports "
            "the single kind the device classified as."
        )
    return text


def device_type_pattern() -> str:
    """The pattern of a legacy ``device_type`` filter: a flagged kind's name, or ``unknown``.

    Unlike the open ``kind`` filter, it names only the kinds that carry a
    flag, in the order their filters are listed.
    """
    names = [*(kind.kind for kind in flagged_kinds()), "unknown"]
    return f"^({'|'.join(re.escape(name) for name in names)})$"


def count_word(n: int) -> str:
    """The number as a word, for a description that counts the kinds' filters."""
    return _COUNT_WORDS[n] if n < len(_COUNT_WORDS) else str(n)


@dataclass(frozen=True)
class KindFilters:
    """What a request asked of the kinds' filters.

    ``kinds`` maps a kind name to whether the device must classify as it (each
    flag the request set); ``device_type`` is the short name of the one kind
    the single-select filter chose, or None.
    """

    kinds: dict[str, bool]
    device_type: str | None = None


def read_kind_filters(values: Mapping[str, Any]) -> KindFilters:
    """The kinds' filters from the values FastAPI passed for the parameters ``kind_filter_params`` added."""
    kinds = {
        kind.kind: bool(values[kind.flag.field])
        for kind in flagged_kinds()
        if kind.flag is not None and values.get(kind.flag.field) is not None
    }
    return KindFilters(kinds=kinds, device_type=values.get(DEVICE_TYPE))


def _flag_parameters() -> list[inspect.Parameter]:
    return [
        inspect.Parameter(
            kind.flag.field,
            inspect.Parameter.KEYWORD_ONLY,
            default=Query(default=None, alias=kind.flag.alias, description=kind.flag.description),
            annotation=Optional[bool],
        )
        for kind in flagged_kinds()
        if kind.flag is not None
    ]


def _device_type_parameter() -> inspect.Parameter | None:
    names = tuple(kind.flag.short_name for kind in flagged_kinds() if kind.flag is not None)
    if not names:
        return None
    return inspect.Parameter(
        DEVICE_TYPE,
        inspect.Parameter.KEYWORD_ONLY,
        default=Query(
            default=None,
            alias="deviceType",
            description=(
                f"Filter by device kind — one of {', '.join(names)}. Additive to the "
                f"{count_word(len(names))} booleans: a single-select UI control can only write one query "
                "parameter, which the booleans cannot express on their own."
            ),
        ),
        # A Literal of the short names the product's kinds give, known only now.
        annotation=Optional[_LITERAL[names]],
    )


def kind_filter_params(*, before: str, device_type_after: str | None = None) -> Callable[[F], F]:
    """Give an endpoint the registered kinds' filter parameters, placed before the parameter ``before``.

    With ``device_type_after``, the single-select ``deviceType`` parameter
    follows that parameter too (none when no kind has a flag). The endpoint
    takes them all as ``**kind_filter_values``.
    """

    def decorate(endpoint: F) -> F:
        signature = inspect.signature(endpoint)
        own = [
            p.replace(kind=inspect.Parameter.KEYWORD_ONLY)
            for p in signature.parameters.values()
            if p.kind is not inspect.Parameter.VAR_KEYWORD
        ]
        names = [p.name for p in own]
        params = own[: names.index(before)] + _flag_parameters() + own[names.index(before) :]
        if device_type_after is not None and (device_type := _device_type_parameter()) is not None:
            at = [p.name for p in params].index(device_type_after) + 1
            params = [*params[:at], device_type, *params[at:]]
        cast("Any", endpoint).__signature__ = signature.replace(parameters=params)
        return endpoint

    return decorate
