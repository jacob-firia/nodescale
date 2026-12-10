# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Shared helper for resolving singletons from `app.state`.

Used by every `Depends()` factory in this package so the same
"is the singleton initialized?" guard is applied consistently and
the same 503 ProblemDetail is returned when something is missing.

Lives in `interfaces/dependencies/` because it is invoked from
dependency factories — both the helper and its callers are part of
the HTTP boundary layer. The 503 ApiError raise stays inside
`interfaces/`: only the HTTP boundary raises HTTP-aware exceptions.
"""

from __future__ import annotations

from typing import TypeVar, cast

from fastapi import Request  # noqa: TC002

from src.infrastructure.errors import ApiError

T = TypeVar("T")


def _resolve_from_state(request: Request, attr_name: str, type_: type[T]) -> T:  # noqa: ARG001
    """Resolve a singleton stored on `request.app.state`.

    Args:
        request: FastAPI request, used to access `app.state`.
        attr_name: Attribute name on `app.state` where the singleton lives
            (e.g. ``"commands_manager"``, ``"registry_client"``).
        type_: The expected type of the singleton, used only for the
            ``cast()`` so static type checkers see the right return type.
            No runtime ``isinstance`` check is performed.

    Returns:
        The singleton stored on ``app.state``, typed as ``T``.

    Raises:
        ApiError: 503 Service Unavailable if the attribute is missing
            or set to ``None``. The error includes the attribute name
            in ``detail`` so failures are easy to diagnose.
    """
    value = getattr(request.app.state, attr_name, None)
    if value is None:
        raise ApiError(
            status=503,
            title="Service Unavailable",
            detail=f"Component '{attr_name}' is not initialized",
            type_uri="urn:problem-type:service-unavailable",
        )
    return cast(T, value)
