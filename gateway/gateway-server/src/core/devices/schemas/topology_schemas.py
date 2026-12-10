# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for mesh topology API responses."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class TopologyLink(CamelModel):
    """A single link in the mesh routing topology."""

    node_id: str = Field(description="Node ID of the node")
    node_mac: str = Field(description="MAC address of the node")
    node_lat: Optional[float] = Field(None, description="Node latitude")
    node_lng: Optional[float] = Field(None, description="Node longitude")
    parent_id: Optional[str] = Field(None, description="Node ID of parent node (None = gateway)")
    parent_mac: Optional[str] = Field(None, description="MAC address of parent node")
    parent_lat: Optional[float] = Field(None, description="Parent latitude")
    parent_lng: Optional[float] = Field(None, description="Parent longitude")
    mesh_rssi: Optional[int] = Field(None, description="Signal level of the node's link to its mesh parent (dBm)")
    rssi_quality: str = Field(description="Signal quality: good, medium, poor, or unknown")


class MeshMapNode(CamelModel):
    """One node of the mesh graph, placed on the map when it joins a node."""

    key: str = Field(description="The node's identity in the graph; edges refer to it")
    role: Literal["border_router", "router", "leaf", "unknown"] = Field(
        description="border_router, router (routes for others), leaf (routes for no one) or unknown"
    )
    node_id: Optional[str] = Field(None, description="Node ID the node joins, if any")
    mac: Optional[str] = Field(None, description="MAC address of the joined node")
    lat: Optional[float] = Field(None, description="Latitude (the gateway's, for the border router)")
    lng: Optional[float] = Field(None, description="Longitude (the gateway's, for the border router)")


class MeshMapEdge(CamelModel):
    """One link of the mesh graph, banded for colour and aged for staleness."""

    src: str = Field(description="Key of the node the link leads from")
    dst: str = Field(description="Key of the node the link leads to")
    kind: Literal["parent", "route", "neighbor"] = Field(
        description="parent (tree uplink), route (next hop toward the border router) or neighbor (a spare link)"
    )
    uplink: bool = Field(description="The source node's preferred route toward the border router")
    source: Literal["node_reported", "border_router", "sweep"] = Field(
        description="Where the link was learned: the node's own report, the border router's state, or a mesh sweep"
    )
    observed_at: datetime = Field(description="When the link was last seen")
    age_s: int = Field(description="Seconds between observedAt and the graph's asOf")
    stale: bool = Field(description="Not seen for longer than the mesh re-confirms its links")
    lq_out: Optional[int] = Field(None, description="Link quality 0-3, source to destination")
    lq_in: Optional[int] = Field(None, description="Link quality 0-3, destination to source")
    link_margin_db: Optional[float] = Field(None, description="Link margin in dB, when reported")
    rssi_dbm: Optional[float] = Field(None, description="Signal strength in dBm (the node's own, for an uplink)")
    rssi_out_dbm: Optional[float] = Field(None, description="Signal of src to dst in dBm, as dst hears it, when known")
    rssi_in_dbm: Optional[float] = Field(None, description="Signal of dst to src in dBm, as src hears it, when known")
    path_cost: Optional[int] = Field(None, description="Route cost to the border router over this link")
    quality: Literal["good", "fair", "weak", "unknown"] = Field(description="Colour band of the link")
    quality_basis: Literal["margin", "rssi", "lq", "none"] = Field(
        description="The measure the band came from: link margin, else RSSI, else link quality"
    )


class TopologyResponse(CamelModel):
    """Mesh topology: the generic graph for the map, plus the original parent links."""

    links: list[TopologyLink] = Field(
        default_factory=list, description="One link per node to its preferred parent (the original shape)"
    )
    gateway_lat: Optional[float] = Field(None, description="Gateway latitude; null when the site location is not set")
    gateway_lng: Optional[float] = Field(None, description="Gateway longitude; null when the site location is not set")
    gateway_location_set: bool = Field(
        False, description="Whether someone has set the site location the gateway is drawn at"
    )
    technology: Optional[Literal["wisun", "thread"]] = Field(None, description="The mesh technology")
    as_of: Optional[datetime] = Field(None, description="When the graph was read")
    complete: bool = Field(False, description="The border router vouches that nothing is missing")
    unreachable: list[str] = Field(
        default_factory=list, description="Keys of nodes the border router asked and got no answer from"
    )
    nodes: list[MeshMapNode] = Field(default_factory=list, description="Every node of the mesh graph")
    edges: list[MeshMapEdge] = Field(default_factory=list, description="Every link of the mesh graph")
