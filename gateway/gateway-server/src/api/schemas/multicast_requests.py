# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Request models for the multicast FOTA endpoints (``/api/v1/firmware/multicast``)."""

from pydantic import Field

from src.core.mfota.rules.fragments import MAX_FRAG_SIZE
from src.core.mfota.rules.pacing import MAX_RATE_PPS
from src.core.shared.schemas.camel_model import CamelModel


class StartMulticastRequest(CamelModel):
    """Request body for POST /api/v1/firmware/multicast/start."""

    processor: str = Field(
        ...,
        description=(
            "What the image is for: an image target's id (GET /api/v1/firmware/targets), "
            "or app (an application bundle). A campaign carries one."
        ),
    )
    version: str = Field(..., description="Library version to broadcast, e.g. '7.1', or a bundle's 'envsensor@0.3.0'")
    node_ids: list[str] = Field(
        ...,
        min_length=1,
        description="Nodes to enroll (fwMainSet or fwCoprocSet = -version; a bundle's app.set = '-<app>@<version>')",
    )
    mesh: str | None = Field(
        default=None,
        description="Mesh to send on (subghz or 2p4ghz). Default: the gateway's Wi-SUN mesh, else its only one.",
    )
    rate_pps: float | None = Field(
        default=None,
        gt=0,
        le=MAX_RATE_PPS,
        description="Packets per second the sender paces to. Default: the mesh's default rate; capped per mesh.",
    )
    frag_size: int | None = Field(
        default=None,
        ge=4,
        le=MAX_FRAG_SIZE,
        multiple_of=4,
        description=(
            "Image bytes per fragment (a multiple of 4). Default: the mesh's, from the firmware settings "
            "(wisunFragSize, threadFragSize), larger if the image needs it."
        ),
    )
    parity: bool = Field(default=True, description="Send the XOR parity tail after each data pass")


class StopMulticastRequest(CamelModel):
    """Request body for POST /api/v1/firmware/multicast/stop."""

    unenroll: bool = Field(
        default=False,
        description=(
            "Also write the campaign processor's fw*set = 0 (a bundle's app.set = '') to the nodes still enrolled, "
            "which closes their receivers."
        ),
    )


class StartMulticastUpdateRequest(CamelModel):
    """Request body for POST /api/v1/firmware/multicast/update/start."""

    targets: dict[str, str] = Field(
        ...,
        min_length=1,
        description=(
            "What to install, by kind: each image target a library version ('1.2'), app a bundle "
            "('envsensor@0.3.0'). Any mix; each kind is broadcast and applied in turn, in the "
            "targets' applyOrder (GET /api/v1/firmware/targets)."
        ),
    )
    node_ids: list[str] = Field(..., min_length=1, description="The nodes to update.")
    mesh: str | None = Field(
        default=None,
        description="Mesh to send on (subghz or 2p4ghz). Default: the gateway's Wi-SUN mesh, else its only one.",
    )
