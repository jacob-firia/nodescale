# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""CoreSiteViewModel and supporting types for the operator home page.

Single endpoint, single cache slot for the operator home page.

**Product-composed shape.** ``/api/v1/site`` is a static *core* route
serving a *shared* schema, so its response model is composed per product exactly
like the device VM-union / gateway-settings-response precedents.
This module holds the **core (product-neutral)** baseline: an honest generic asset
rollup — device counts, connectivity, firmware version, system health. A product
whose packs add no rollup (``src.composition.demo``) serves ``CoreSiteViewModel``. A pack
contributes its own rollup sections as riders (the full site view model that product
serves), so they stay in the pack and never leak into the generic slice.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, computed_field

from src.core.shared.schemas.camel_model import CamelModel

# --- Fleet rollup (generic) ---


class AlarmsBySeverity(CamelModel):
    critical: int
    warning: int
    info: int


class CoreFleetRollup(CamelModel):
    """Product-neutral fleet rollup — asset counts, connectivity, alarm counts.

    A pack augments this with its own rollup fields via its site rollup rider; a
    product whose packs add none serves this generic shape unchanged.
    """

    total_devices: int
    online_devices: int
    offline_devices: int
    alarms_by_severity: AlarmsBySeverity


# --- System health ---

ServiceStatus = Literal["online", "offline", "degraded", "unknown"]


class CoreNetworkServices(CamelModel):
    """The gateway's links in the site view: the core's, the mesh.

    A product whose packs add status rows names them on a subclass, which its
    site view model's ``system`` section carries.
    """

    mesh: ServiceStatus


class CoreSystemHealth(CamelModel):
    cpu_pct: int | None
    memory_pct: int | None
    disk_pct: int | None
    network: CoreNetworkServices


# --- Top-level (generic) ---


class CoreSiteViewModel(CamelModel):
    """Core (product-neutral) operator home-page shape — the framework's baseline.

    A product whose packs add no rollup (``src.composition.demo``) serves this shape, so
    no pack's rollup sections enter its OpenAPI surface. A pack that adds them contributes
    the full site view model for its product, mirroring ``CoreGatewaySettingsResponse``
    and the device VM-union.
    """

    site_name: str
    gateway_id: str
    lat: float | None
    lng: float | None
    time_zone: str = Field(..., description="IANA timezone (e.g. America/Los_Angeles).")
    gateway_version: str | None
    uptime: int = Field(..., description="Gateway uptime in seconds.")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def seconds_since_last_heard(self) -> int:
        """Always 0 — the gateway is reporting its own clock."""
        return 0

    fleet: CoreFleetRollup
    system: CoreSystemHealth

    # --- Mesh expected-down fleet count (reboot intent tracking) ---
    expected_down_count: int = Field(
        0,
        description=(
            "Count of nodes currently in a gateway-initiated expected-down window "
            "(operator reboot or OTA install). Zero when no nodes are expected-down."
        ),
    )
