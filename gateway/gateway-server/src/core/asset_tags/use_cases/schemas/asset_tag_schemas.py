# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic response and request models for the asset-tags API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import ConfigDict, Field

from src.core.asset_tags.constants import AssetTagFreshness, AssetTagType
from src.core.shared.schemas.camel_model import CamelModel


class AssetTagPosition(CamelModel):
    """Estimated geographic position of an asset tag.

    ``method`` discriminates the estimation strategy:
    ``"weighted_centroid"`` for ≥2 commissioned anchors and
    ``"single_anchor_proximity"`` for n=1 (position is the anchor's
    coordinates; the client renders an "approximate" mark).
    """

    lat: float
    lng: float
    uncertainty_m: float = Field(..., ge=0.0)
    n_anchors: int = Field(..., ge=1)
    method: Literal["weighted_centroid", "single_anchor_proximity"] = "weighted_centroid"


class AssetTagSummary(CamelModel):
    """One row in ``GET /api/v1/asset-tags``.

    ``last_seen_by`` and ``strongest_device_id`` are *different* device
    MACs in general:

    * ``last_seen_by`` — whichever node most recently reported this
      tag in any poll cycle. Useful for "freshest reporter" displays;
      flips between observers as polling rotates.
    * ``strongest_device_id`` — the node whose qualifying observation
      currently has the highest RSSI (i.e. the one that is *physically
      closest* to the tag). Stable across polls so long as the strongest
      observer doesn't change. This is what the UI's "Strongest WP"
      column, the per-node filter, and the site-map's single-anchor
      placement all want: keying them on the freshest reporter instead
      makes a tag hop between nodes from one poll to the next.
    """

    mac: str
    first_seen_at: datetime
    last_seen_at: datetime
    last_seen_by: str
    strongest_device_id: str
    observing_node_count: int = Field(..., ge=1)
    strongest_rssi_dbm: float
    position: Optional[AssetTagPosition] = None
    freshness: AssetTagFreshness
    commissioned_type: AssetTagType | None = None
    label: str | None = None


class NodeAssetTagRow(CamelModel):
    """One tag as seen by one specific node."""

    mac: str
    last_rssi_dbm: float
    last_seen_at: datetime
    sighting_count: int = Field(..., ge=1)


class NodeAssetTagsResponse(CamelModel):
    """Body of ``GET /api/v1/nodes/{id}/asset-tags``."""

    node_id: str
    threshold_dbm: float
    tags: list[NodeAssetTagRow]


class TagObservationRow(CamelModel):
    """One node's current observation of one tag.

    ``node_id`` is the config-level id the node list keys rows by
    (``NodeSummaryFlat.id``); ``device_id`` is the registry/mesh key
    (``NodeSummaryFlat.mac_address``). They differ in general — both
    are provided so clients can join on either.
    """

    node_id: str
    device_id: str
    rssi_dbm: float
    last_seen_at: datetime
    sighting_count: int = Field(..., ge=1)


class TagObservationsResponse(CamelModel):
    """Body of ``GET /api/v1/asset-tags/{mac}/observations``.

    The inverse of ``NodeAssetTagsResponse``: one tag, every node
    with a qualifying observation of it, sorted strongest-RSSI-first. An
    empty ``observations`` list on a known tag means "currently heard by
    nobody" — deliberately distinct from the 404 an unknown MAC returns.
    """

    tag_mac: str
    threshold_dbm: float
    observations: list[TagObservationRow]


class AssetTagSettingsResponse(CamelModel):
    """Body of ``GET /api/v1/asset-tags/settings``."""

    gw_rssi_threshold_dbm: float
    tag_control_enabled: bool
    activation_dwell_sec: int
    clearout_grace_sec: int
    identify_lamp_enabled: bool
    updated_at: Optional[datetime] = None


class UpdateAssetTagSettingsRequest(CamelModel):
    """Body of ``PUT /api/v1/asset-tags/settings``.

    Sparse: only fields present in the body are written. Unknown keys
    are rejected with 422 to catch stale clients.
    """

    model_config = ConfigDict(extra="forbid")

    gw_rssi_threshold_dbm: Optional[float] = Field(
        None,
        ge=-100.0,
        le=0.0,
        description="Read-time RSSI filter in dBm; observations weaker than this are excluded.",
    )
    tag_control_enabled: Optional[bool] = Field(
        None,
        description="Master enable for the tag-triggered device-control rule engine.",
    )
    activation_dwell_sec: Optional[int] = Field(
        None,
        ge=0,
        le=600,
        description="Seconds a tag must be continuously present before the rule engine acts.",
    )
    clearout_grace_sec: Optional[int] = Field(
        None,
        ge=0,
        le=3600,
        description="Seconds after a tag disappears before the rule engine reverts the action.",
    )
    identify_lamp_enabled: Optional[bool] = Field(
        None,
        description="Enable the identify lamp on the nearest device when an inspection tag is present.",
    )


class CommissionAssetTagRequest(CamelModel):
    """Body of ``PUT /api/v1/asset-tags/{mac}/commission``."""

    model_config = ConfigDict(extra="forbid")

    type: AssetTagType
    label: str | None = None


class AssetTagCommissioningRecord(CamelModel):
    """Response body for commission/re-type operations."""

    mac: str
    type: AssetTagType
    label: str | None
    created_at: datetime
    updated_at: datetime


class AssetTagTypeInfo(CamelModel):
    """One entry in ``GET /api/v1/asset-tags/types``."""

    id: AssetTagType
    display_name: str
    description: str
    preset: int | None = Field(
        ...,
        description=(
            "The preset a device near a tag of the type is put in, in the product's own "
            "numbering, or null when the type sets none."
        ),
    )
    lights_lamp: bool


class AssetTagTypesResponse(CamelModel):
    """Body of ``GET /api/v1/asset-tags/types``."""

    types: list[AssetTagTypeInfo]


# ── Demo Mode Schemas ──────────────────────────────────────────────────────


class DemoSightingRequest(CamelModel):
    """Body of ``POST /api/v1/asset-tags/demo/sightings``.

    ``rssi_dbm`` must be in the range [-120, -1] (valid BLE RSSI).
    ``tag_mac`` must be a valid colon-separated 48-bit MAC address.
    """

    model_config = ConfigDict(extra="forbid")

    tag_mac: str = Field(
        ...,
        description=("48-bit BLE MAC address in colon-separated hex form, e.g. 'aa:bb:cc:dd:ee:ff'. Case-insensitive."),
        pattern=r"^[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}$",
    )
    node_id: str = Field(
        ...,
        min_length=1,
        description="Device / node ID that should report this simulated sighting.",
    )
    rssi_dbm: float = Field(
        ...,
        ge=-120.0,
        le=-1.0,
        description="Simulated RSSI in dBm. Must be negative (BLE RSSI is always negative).",
    )


class DemoSighting(CamelModel):
    """One active simulated sighting returned by ``GET /api/v1/asset-tags/demo``."""

    tag_mac: str
    node_id: str
    rssi_dbm: float


class ClearDemoSightingRequest(CamelModel):
    """Optional body of ``DELETE /api/v1/asset-tags/demo/sightings``.

    When both ``tag_mac`` and ``node_id`` are provided, only that
    specific sighting is removed. When the body is omitted (or both fields
    are ``None``), all sightings are cleared.
    """

    model_config = ConfigDict(extra="forbid")

    tag_mac: Optional[str] = Field(
        None,
        description="MAC of the specific sighting to remove.",
        pattern=r"^[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}$",
    )
    node_id: Optional[str] = Field(
        None,
        description="Node ID of the specific sighting to remove.",
    )


class DemoModeStatusResponse(CamelModel):
    """Body of ``GET /api/v1/asset-tags/demo``."""

    enabled: bool
    sightings: list[DemoSighting]
