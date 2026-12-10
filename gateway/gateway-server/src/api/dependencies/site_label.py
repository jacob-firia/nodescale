# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How a refusal names this gateway: its site name, else its host name."""

from __future__ import annotations

import logging
import socket
from typing import Any

log = logging.getLogger(__name__)


def gateway_label(app: Any) -> str:
    """The site name an owner gave this gateway, or its host name when it has none or cannot be read."""
    from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

    factory = getattr(app.state, "session_factory", None)
    if factory is not None:
        try:
            with factory() as db:
                row = db.query(GatewaySettingsModel).first()
                if row is not None and row.site_name:
                    return str(row.site_name)
        except Exception:  # noqa: BLE001 -- a name the gateway cannot read falls back to the host's
            log.debug("Could not read the site name", exc_info=True)
    return socket.gethostname()
