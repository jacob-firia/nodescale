# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The one refusal for writing the commissioned flag outside its audited route.

``node.commissioned`` is an ordinary RW_NV property on the wire, so every
generic property write could carry it. On a kind whose service state moves
hardware it decides whether the firmware lets the node move, so changing it
has to go through
``PATCH /nodes/{id}/commissioned``: that route records who changed it and
why, the console asks for a confirm before calling it, and it refuses an
agent's change on a kind whose service state moves hardware. Each generic write
route calls this guard first, so none of them is a way around that route.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.devices.constants.commissioned_property import COMMISSIONED_FEATURE_SET, COMMISSIONED_PROPERTY
from src.infrastructure.errors.base_exceptions import ApiError

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

__all__ = ["refuse_unaudited_commissioned_write"]


def refuse_unaudited_commissioned_write(node_id: str, properties: Mapping[str, Collection[str]]) -> None:
    """Raise a 409 naming the audited route when *properties* include the commissioned flag.

    *properties* maps a feature set to the names written in it; a write that
    carries the flag beside other properties is refused whole, since applying
    the rest would be the same unaudited change with fewer witnesses.
    """
    if COMMISSIONED_PROPERTY in (properties.get(COMMISSIONED_FEATURE_SET) or ()):
        raise ApiError(
            status=409,
            title="Conflict",
            detail=(
                f"{COMMISSIONED_FEATURE_SET}.{COMMISSIONED_PROPERTY} is not writable here; "
                f"use PATCH /nodes/{node_id}/commissioned, which records who "
                "changed it and why"
            ),
            type_uri="urn:problem-type:commissioned-write-not-audited",
        )
