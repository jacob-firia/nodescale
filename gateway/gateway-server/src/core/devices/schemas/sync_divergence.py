# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request and response shapes for the seeded sync-divergence fixture.

Dev-only, but on the OpenAPI surface deliberately: the Playwright scripts and
the `ot` verification scripts call this endpoint through the same generated
client as everything else, and a fixture whose shape is not in the contract is
one the FE has to hand-type and can silently drift from.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field

from src.core.devices.schemas.sync import PropertySyncInfo
from src.core.shared.schemas.camel_model import CamelModel

DivergenceShape = Literal["pending", "stuck", "offline_queued"]


class SeedSyncDivergenceRequest(CamelModel):
    """Knobs for the seed. Every field has a working default."""

    value: float = Field(
        5.0,
        description=(
            "Value to write. Stepped up by one if a node already reports it, so the seed "
            "always stages a real divergence rather than a write that converges on the ACK."
        ),
    )
    node_ids: Optional[list[str]] = Field(
        None,
        description=(
            "Exactly which nodes to stage, in shape order (pending, stuck, offline_queued). "
            "Omit to take the first three reporting the property in ID order — stable on a warm "
            "fleet, but a node that has not answered a poll yet is not a candidate, so a caller "
            "that will assert against a named node should say which."
        ),
    )
    stuck_poll_intervals: float = Field(
        3.0,
        gt=2.0,
        description=(
            "How many poll intervals to backdate the stuck node's episode by. Must exceed "
            "the STUCK threshold of 2; the bound is enforced here so a caller cannot ask "
            "for a stuck node and receive a merely-pending one."
        ),
    )


class SeededDivergenceNode(CamelModel):
    """One staged node, and what the gateway now says about it."""

    shape: DivergenceShape
    node_id: str
    device_id: str
    feature_set: str
    property_name: str
    sync: Optional[PropertySyncInfo] = Field(
        None,
        description=(
            "The judged block as the device page reads it, taken after the seed settled. "
            "Null means the seed did not land — treat it as a failed fixture, not an "
            "absent property."
        ),
    )


class SeededDivergence(CamelModel):
    nodes: list[SeededDivergenceNode]
    poll_interval_sec: float = Field(
        ...,
        description=(
            "The cadence the seed scaled its backdating to. Reported because the STUCK "
            "threshold is defined in poll intervals, so a caller reproducing the timing "
            "needs the unit as well as the number."
        ),
    )
