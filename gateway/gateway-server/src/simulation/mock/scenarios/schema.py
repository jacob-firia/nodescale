# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Scenario schema definitions using Pydantic.

Provides YAML validation for scenario configuration files.
"""

from __future__ import annotations

import platform
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from src.mesh.wire import ADVERTISE_PORT


def get_loopback_interface() -> str:
    """Get the loopback interface name for the current platform.

    Returns:
        'lo0' on macOS/BSD, 'lo' on Linux
    """
    system = platform.system()
    if system == "Darwin" or system in ("FreeBSD", "OpenBSD", "NetBSD"):  # macOS
        return "lo0"
    # Linux and others
    return "lo"


def get_valid_templates() -> list[str]:
    """Return the valid node-template names.

    The runtime template registry is the ONE source of truth: this
    delegates to ``NodeFactory.get_available_templates`` (which
    registers the core baseline on first use), so a scenario's valid template set
    is exactly what the composed product registered — no second, hand-synced
    declaration (the former ``NodeTemplateType`` Literal / ``NODE_TEMPLATES``
    dict) left to drift.
    """
    from src.simulation.mock.scenarios.factory import NodeFactory

    return NodeFactory.get_available_templates()


class EmitSparseEntry(BaseModel):
    """One (feature_set, prop_name) pair to opt-in for sparse-delta wire form.

    When applied to a node's DifferentialSnapshot, partial changes on the
    referenced FLOAT_ARRAY property emit the firmware's sparse wire form
    ``[mask, [values_at_set_bits]]`` instead of the full array.
    """

    feature_set: str = Field(..., description="Feature set name (e.g. 'tagctl').")
    prop_name: str = Field(..., description="Property name (e.g. 'tag_rssi').")


class ScenarioNodeConfig(BaseModel):
    """Configuration for a single mock node."""

    device_id: str | None = Field(
        default=None,
        description="Explicit device ID. If not provided, auto-generated from template.",
    )
    template: str = Field(
        default="envsensor",
        description=(
            "Node type template name. Resolved against the runtime template "
            "registry at node creation (NodeFactory.create_node); an "
            "unregistered name fails loud there — the composed product's "
            "registry is the single source of valid names, not a hand-maintained "
            "enum. See get_valid_templates() for the current set."
        ),
    )
    count: int = Field(
        default=1,
        ge=1,
        le=1000,
        description="Number of nodes to create from this config.",
    )
    id_pattern: str = Field(
        default="node_{i:03d}",
        description="Pattern for auto-generating device IDs. Use {i} for index.",
    )
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="Template-specific configuration options.",
    )
    secure: bool = Field(
        default=False,
        description=(
            "Act as a secure firmware build: answer over the mesh only the console lines "
            "shared/mesh_commands.py classes mesh-read, and refuse every other with the "
            "firmware's reply (simulation/mock/core/secure_node.py)."
        ),
    )
    site_key: str | None = Field(
        default=None,
        pattern=r"^[0-9a-fA-F]{128}$",
        description=(
            "The site key a secure node was given over USB (`site key <hex>`): the public "
            "key's X then Y, 128 hex digits. A secure node installs only bundles it signed, "
            "and none while it has no key."
        ),
    )
    emit_sparse: list[EmitSparseEntry] = Field(
        default_factory=list,
        description=(
            "Per-node opt-in list of (feature_set, prop_name) pairs that should "
            "emit the firmware's sparse-delta wire form on partial changes. "
            "Applied via MockNode.configure_emit_sparse after node construction."
        ),
    )

    @model_validator(mode="after")
    def _check_id_pattern_uniqueness(self) -> ScenarioNodeConfig:
        # When count > 1 with no explicit device_id, the id_pattern must
        # actually use the {i} field (any format spec) so each node gets
        # a unique ID. Otherwise the registry collapses them into one
        # entry and observations target an unpredictable subset.
        # Production has this latent bug; the validator catches it at
        # parse time. Use string.Formatter so {i:02d} and {i} both match.
        if self.count > 1 and self.device_id is None:
            from string import Formatter

            field_names = {fname for _, fname, _, _ in Formatter().parse(self.id_pattern) if fname is not None}
            if "i" not in field_names:
                raise ValueError(
                    f"id_pattern '{self.id_pattern}' has no '{{i}}' placeholder "
                    f"but count={self.count}; nodes would collide on the same ID. "
                    f"Add '{{i}}' to id_pattern (e.g., 'node-{{i}}') or set count=1."
                )
        return self


def _coerce_mac_value(value: Any) -> int:
    # Pydantic before-validators receive raw input from YAML/dict, so the
    # parameter type is Any. We narrow it here.
    if isinstance(value, bool):
        # bool is an int subclass in Python; reject it explicitly so True/False
        # don't silently coerce to 1/0.
        raise TypeError("mac must be int or string, got bool")
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value, 16) if value.lower().startswith("0x") else int(value)
        except ValueError as exc:
            raise ValueError(f"mac '{value}' is not valid") from exc
    raise TypeError(f"mac must be int or string, got {type(value).__name__}")


class WorldTagConfig(BaseModel):
    """A tag entry in the scenario-level world pool.

    Input forms for `mac`:
      - int: passed through as-is (after 48-bit range check)
      - hex string ("0xABC", case-insensitive): decoded to int
      - decimal string ("2748"): decoded to int
    """

    name: str | None = None
    mac: int

    @field_validator("mac", mode="before")
    @classmethod
    def _coerce_mac(cls, value: Any) -> int:
        coerced = _coerce_mac_value(value)
        if coerced < 0:
            raise ValueError("mac must be non-negative")
        if coerced >= (1 << 48):
            raise ValueError(f"mac 0x{coerced:X} exceeds 48 bits")
        return coerced


class TagObservationConfig(BaseModel):
    """A single (tag, rssi) entry under initial_observations[device_id].

    Input forms for `tag`:
      - int: a raw MAC literal (auto-registered into world_tags by the loader)
      - hex string ("0xABC"): coerced to int and treated as a MAC literal
      - bare string ("welder"): a name reference into world_tags

    Names cannot begin with "0x"/"0X" — those are unconditionally treated as
    hex MAC literals.
    """

    tag: str | int
    rssi: float

    @field_validator("tag", mode="before")
    @classmethod
    def _coerce_tag(cls, value: Any) -> str | int:
        # Reject bool explicitly — bool is an int subclass in Python, so
        # `tag: true` from YAML would otherwise silently coerce to MAC 0x1
        # and auto-register an unintended observation.
        if isinstance(value, bool):
            raise TypeError("tag must be int or string, got bool")
        # Accept ints, hex strings (treated as MAC), and bare names.
        # Strings starting with "0x"/"0X" are unconditionally treated as MAC
        # literals — names cannot begin with that prefix.
        if isinstance(value, str) and value.lower().startswith("0x"):
            return _coerce_mac_value(value)
        return value


class ScenarioConfig(BaseModel):
    """Configuration for a complete scenario."""

    name: str = Field(
        ...,
        description="Human-readable scenario name.",
    )
    description: str = Field(
        default="",
        description="Detailed scenario description.",
    )
    nodes: list[ScenarioNodeConfig] = Field(
        default_factory=list,
        description="List of node configurations.",
    )
    gateway_interface: str = Field(
        default="lo",
        description="Network interface for gateway communication.",
    )

    @field_validator("gateway_interface")
    @classmethod
    def normalize_loopback_interface(cls, v: str) -> str:
        """Convert 'lo' to platform-specific loopback interface name."""
        if v == "lo":
            return get_loopback_interface()
        return v

    coap_port_base: int = Field(
        default=5700,
        ge=1024,
        le=65000,
        description="Base port for CoAP servers (increments per node).",
    )
    udp_port: int = Field(
        default=ADVERTISE_PORT,
        description="UDP port for multicast discovery.",
    )

    world_tags: list[WorldTagConfig] = Field(default_factory=list)
    initial_observations: dict[str, list[TagObservationConfig]] = Field(default_factory=dict)

    commission_observers: bool = Field(
        default=False,
        description=(
            "When true, the dev start-scenario route auto-commissions every "
            "node-{device_id} that appears as a key in initial_observations, "
            "so the asset-tag layer on the site map has anchor positions to "
            "project against. Demo scenarios opt in; e2e scenarios opt out so "
            "tests can stage commissioning explicitly."
        ),
    )

    @model_validator(mode="after")
    def _check_world_tag_uniqueness(self) -> ScenarioConfig:
        seen_macs: set[int] = set()
        seen_names: set[str] = set()
        for tag in self.world_tags:
            if tag.mac in seen_macs:
                raise ValueError(f"duplicate MAC in world_tags: 0x{tag.mac:X}")
            seen_macs.add(tag.mac)
            if tag.name is not None:
                if tag.name in seen_names:
                    raise ValueError(f"duplicate tag name in world_tags: '{tag.name}'")
                seen_names.add(tag.name)
        return self

    def get_total_node_count(self) -> int:
        """Calculate total number of nodes in scenario."""
        return sum(n.count for n in self.nodes)


class ScenarioListItem(BaseModel):
    """Summary of a scenario for listing."""

    name: str
    description: str
    node_count: int
    source: Literal["builtin", "custom"]
