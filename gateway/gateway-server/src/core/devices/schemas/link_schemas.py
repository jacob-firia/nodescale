# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Response schema for a device's links (``src/mesh/device_links.py``)."""

from datetime import datetime
from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class DeviceLinkView(CamelModel):
    """One radio's presence on one mesh, as the device page shows it."""

    mesh: str = Field(..., description="The mesh (its radio's id) the link is on")
    link_mac: str = Field(..., description="The radio's MAC, as the mesh's routing graph knows it")
    address: str = Field(..., description="The IPv6 address the link last registered from")
    active: bool = Field(..., description="Whether the device is reached through this link now")
    last_heard: Optional[datetime] = Field(
        None,
        description=(
            "When the link was last heard: for the active link the device's last answer, "
            "else its last answer before it moved"
        ),
    )
