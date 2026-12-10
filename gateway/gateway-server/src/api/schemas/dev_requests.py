# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for dev/testing API endpoints.

These Pydantic models are used exclusively as router body parameters
for input validation.
"""

from collections.abc import Mapping
from typing import Any, ClassVar, Literal, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class MockNetNodeCommandRequest(CamelModel):
    """Command to send to a node.

    ``command`` is validated by the dispatch registry in
    ``MockNetwork.send_command`` (the core's verbs and the composed packs') —
    the single source of truth for the verb set. A Literal here silently
    drifted from that registry (it predated ``set_env_reading``), so the
    schema accepts any string and an unknown verb surfaces as the
    dispatcher's 400 with the valid-verb list. Mirrors ``NodeCommand`` in
    ``src/simulation/mock/control/schemas.py`` — keep the two in sync.
    """

    command: str = Field(..., description="Command name (validated by the MockNetwork command registry)")
    args: dict[str, Any] = Field(default_factory=dict, description="Command arguments")


class MockNetFleetCommandRequest(CamelModel):
    """Fleet-wide control command targeting every registered mock node.

    Unlike ``MockNetNodeCommandRequest`` there is no node id — the verb spans
    the whole registry. ``args`` for ``fleet_offline`` may carry
    ``auto_restore_after_seconds`` (number) to schedule a deferred
    ``fleet_online``; latest-call-wins cancels any prior pending restore.
    ``fleet_link_quality`` takes the same ``delay_ms`` / ``loss_rate`` args as
    the per-node ``set_link_quality`` and applies them to every node.
    """

    command: Literal[
        "fleet_offline",
        "fleet_online",
        "fleet_link_quality",
    ] = Field(..., description="Fleet command name")
    args: dict[str, Any] = Field(default_factory=dict, description="Command arguments")


class MockNetToggleRequest(CamelModel):
    """Request to toggle the in-process mock network."""

    enabled: bool


class WaitForRequest(CamelModel):
    """Request body for POST /api/v1/dev/wait-for.

    Polls a deterministic observable until it equals the expected value or the
    timeout elapses, driving the system between checks (a mesh poll for a
    ``node``). Removes the manual drive → poll → read loop from the verify
    cycle. A pack with observables of its own gives a subclass in the
    ``wait_for`` slot, which names them in ``observables``.
    """

    #: Each target and the fields it observes.
    observables: ClassVar[Mapping[str, frozenset[str]]] = {"node": frozenset({"online"})}
    #: The targets read off a mock node by ``device_id``. Every other target is read
    #: from ``app.state.wait_for_<target>``, which the pack that adds it sets.
    node_targets: ClassVar[frozenset[str]] = frozenset({"node"})

    target: str = Field(..., description="What to observe: a mesh node ('node').")
    field: str = Field(..., description="Observable field. node: 'online'.")
    equals: bool | int | float | str = Field(..., description="Value the field must reach to match.")
    tolerance: Optional[float] = Field(
        None,
        ge=0,
        description=(
            "Match numerically within +/- this band instead of exactly. A reading "
            "that settles near its target and carries sensor noise needs one: an "
            "exact compare never matches it."
        ),
    )
    device_id: Optional[str] = Field(None, description="Device ID (required when the target is a node).")
    timeout_seconds: float = Field(10.0, gt=0, le=300, description="Give up after this many seconds.")
    poll_interval_seconds: float = Field(0.1, gt=0, le=10, description="Delay between attempts.")
    force_check: bool = Field(
        True, description="A target a pack observes: have its source checked again before each attempt."
    )
    drive_poll: bool = Field(True, description="A node target: run a mesh poll each attempt.")
