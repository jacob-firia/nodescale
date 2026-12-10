# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The outbound connector's settings and status: owner only.

The connector POSTs the gateway's heartbeat and alarm events to a receiver the owner runs. These
routes set where (``PUT /settings``), read back what is set without the token
(``GET /settings`` answers ``token_set``), and show how delivery is going (``GET /status``).
The payload is described in ``src/core/connector/payload.py`` (experimental).
"""

from typing import Any

from fastapi import APIRouter, Depends

from src.api.authz import Role, min_role
from src.api.dependencies.connector_deps import get_connector
from src.api.schemas.connector import ConnectorSettingsUpdate, ConnectorSettingsView, ConnectorStatusView
from src.core.connector.settings import merge
from src.infrastructure.response.envelope import ApiResponse, envelope

router = APIRouter(prefix="/api/v1/connector", tags=["Connector"])


@router.get("/settings", response_model=ApiResponse[ConnectorSettingsView], dependencies=[min_role(Role.OWNER)])
async def get_connector_settings(connector: Any = Depends(get_connector)) -> ApiResponse[ConnectorSettingsView]:
    """The receiver settings in force, with ``token_set`` in place of the token."""
    return envelope(ConnectorSettingsView(**connector.settings.public_view()))


@router.put("/settings", response_model=ApiResponse[ConnectorSettingsView], dependencies=[min_role(Role.OWNER)])
async def update_connector_settings(
    body: ConnectorSettingsUpdate,
    connector: Any = Depends(get_connector),
) -> ApiResponse[ConnectorSettingsView]:
    """Change the receiver settings; fields left out keep their value.

    Refused with 422 when the result cannot be used (an http:// URL where only https:// is
    allowed, a URL with a user name, turning on with no URL), and with 507 when the settings
    file cannot be written. Either way the settings in force do not change.
    """
    new = merge(
        connector.settings,
        enabled=body.enabled,
        url=body.url,
        token=body.token,
        clear_token=body.clear_token,
        heartbeat_interval_s=body.heartbeat_interval_s,
    )
    # A ConnectorSettingsError (422) or ConnectorStorageError (507) is answered by the
    # framework's problem handlers (src/infrastructure/errors/handler_registrations.py).
    connector.configure(new)
    return envelope(ConnectorSettingsView(**connector.settings.public_view()))


@router.get("/status", response_model=ApiResponse[ConnectorStatusView], dependencies=[min_role(Role.OWNER)])
async def get_connector_status(connector: Any = Depends(get_connector)) -> ApiResponse[ConnectorStatusView]:
    """How delivery to the receiver is going: queue depth, drops, last send and last error."""
    return envelope(ConnectorStatusView(**connector.status()))
