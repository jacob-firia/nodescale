# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pydantic schemas for system version and update endpoints."""

from typing import Optional

from pydantic import Field

from src.core.shared.schemas.camel_model import CamelModel


class InstalledPack(CamelModel):
    """A pack the running gateway composes."""

    id: str = Field(description="The pack's id")
    version: str = Field(
        description="The pack's version: the gateway software's, since a pack is built into the gateway image"
    )


class SystemVersionResponse(CamelModel):
    """Current system version info, and what a client needs to know the gateway can do."""

    version: str = Field(description="Semantic version (e.g. '0.1.8')")
    image_tag: Optional[str] = Field(default=None, description="Docker image tag if running in container")
    core_version: str = Field(
        default="unknown", description="The NodeScale framework version the gateway runs ('unknown' if not installed)"
    )
    pack_contract: Optional[str] = Field(
        default=None, description="The pack contract the framework implements: a pack manifest's apiVersion"
    )
    packs: list[InstalledPack] = Field(default_factory=list, description="The packs the gateway composes")


class AvailableVersion(CamelModel):
    """A single available version from the registry."""

    version: str = Field(description="Semantic version tag")
    is_current: bool = Field(description="Whether this is the running version")
    is_newer: bool = Field(description="Whether this is newer than the running version")


class SystemUpdatesResponse(CamelModel):
    """Available updates info."""

    current_version: str
    available_versions: list[AvailableVersion]
    update_available: bool = Field(description="True if any version is newer than current")
