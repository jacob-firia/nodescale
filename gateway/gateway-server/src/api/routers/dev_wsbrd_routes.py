# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Drive the mock-mode wsbrd stand-in (dev only).

A laptop has no radio, so the Wi-SUN card's radio states -- stopped, stuck
restarting, running on values the file does not hold -- cannot happen by
themselves. This route sets them. Mounted under ``/api/v1/dev`` only when dev
endpoints are enabled.

The config side needs no route: edit the dev copy of wsbrd.conf (the folder
``WSBRD_CONFIG_DIR`` names) and the next read shows it, as on a gateway.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz.require import min_role
from src.api.dependencies.wisun_deps import get_wsbrd_fake_radio
from src.api.schemas.dev.wsbrd_schemas import WsbrdDevStateRequest, WsbrdDevStateResponse
from src.core.auth.roles import Role
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter()

# Request fields that map straight onto FakeWsbrdRadio.set_state.
_DIRECT_FIELDS = ("status", "dbus", "running_name", "running_size", "restart_count", "refuse_size", "refuse_name")


# Owner: a dev route that drives the radio stand-in (viewer-roles contract,
# "dev and mock-network routes").
@router.post("/wsbrd", response_model=ApiResponse[WsbrdDevStateResponse], dependencies=[min_role(Role.OWNER)])
async def set_dev_wsbrd_state(
    body: WsbrdDevStateRequest,
    radio: Any = Depends(get_wsbrd_fake_radio),
) -> ApiResponse[WsbrdDevStateResponse]:
    """Set the stand-in wsbrd's state, and return it. An empty body only reads it."""
    given = body.model_fields_set
    if "stored_name" in given:
        radio.write_stored_name(body.stored_name)
    if body.start_from_config:
        radio.start_from_config()
    radio.set_state(**{name: getattr(body, name) for name in _DIRECT_FIELDS if name in given})
    return envelope(WsbrdDevStateResponse(**radio.snapshot()))
