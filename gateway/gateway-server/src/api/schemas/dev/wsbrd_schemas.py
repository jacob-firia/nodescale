# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Schemas for POST /api/v1/dev/wsbrd, the mock-mode wsbrd control."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import Field

from src.core.gateway.use_cases.schemas.gateway_schemas import WisunSize
from src.core.shared.schemas.camel_model import CamelModel

# Docker's container statuses. "running" with dbus false is a wsbrd that has
# started but not yet registered on D-Bus.
WsbrdContainerStatus = Literal["created", "running", "paused", "restarting", "removing", "exited", "dead"]


class WsbrdDevStateRequest(CamelModel):
    """Set the stand-in wsbrd's state. Every field is optional; those left out are kept.

    Applied in this order: ``storedName``, then ``startFromConfig``, then the
    direct values -- so one call can stage storage, start on the dev
    wsbrd.conf the way wsbrd would, and then adjust the result.
    """

    status: Optional[WsbrdContainerStatus] = Field(None, description="Docker's State.Status for the container")
    dbus: Optional[bool] = Field(None, description="Whether wsbrd answers on D-Bus while running")
    running_name: Optional[str] = Field(
        None, description="WisunNetworkName on D-Bus; null for a wsbrd without the property"
    )
    running_size: Optional[WisunSize] = Field(None, description="WisunSize on D-Bus; null for a wsbrd without it")
    restart_count: Optional[int] = Field(None, ge=0, description="Docker's RestartCount")
    stored_name: Optional[str] = Field(None, description="Write this name into br-info; an empty string removes it")
    refuse_size: Optional[WisunSize] = Field(
        None,
        description=(
            "A size the stand-in will not start with (it loops, as wsbrd does on a config it refuses), to try "
            "the undo of a size change; null starts on any size"
        ),
    )
    refuse_name: Optional[str] = Field(
        None,
        description=(
            "A network name the stand-in will not start under (it loops), to try the undo of a rename's "
            "switch; null starts under any name"
        ),
    )
    start_from_config: bool = Field(
        False, description="Start as wsbrd would on the dev wsbrd.conf and br-info, refusing what wsbrd refuses"
    )


class WsbrdDevStateResponse(CamelModel):
    """The stand-in wsbrd's state after the request."""

    status: str
    dbus: bool
    running_name: Optional[str]
    running_size: Optional[str]
    restart_count: int
    stored_name: Optional[str]
    refuse_size: Optional[str]
    refuse_name: Optional[str]
