# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""SQLAlchemy model for a device's links (``src/mesh/device_links.py``).

One row per (mesh, link MAC): a radio's presence on a mesh and the device it
belongs to. Written on a registration that adds a link or moves a device, never
per poll, so a gateway's eMMC sees a write when a node joins or moves.
"""

from __future__ import annotations

from sqlalchemy import Boolean, Float, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from src.infrastructure.database import Base


class DeviceLinkModel(Base):
    """One radio's presence on one mesh."""

    __tablename__ = "device_links"
    __table_args__ = (Index("ix_device_links_device_id", "device_id"),)

    #: The mesh (its radio's id).
    mesh_id: Mapped[str] = mapped_column(String, primary_key=True)
    #: The radio's MAC, as the mesh's routing graph knows it.
    link_mac: Mapped[str] = mapped_column(String, primary_key=True)
    #: The unit the link belongs to: what the registry, the node and the cloud key on.
    device_id: Mapped[str] = mapped_column(String, nullable=False)
    #: The IPv6 address the link last registered from.
    address: Mapped[str] = mapped_column(String, nullable=False)
    #: Epoch seconds the link was last heard (see ``MeshLink.last_heard``).
    last_heard: Mapped[float | None] = mapped_column(Float, nullable=True)
    #: Whether this is the device's link now. Exactly one per device.
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
