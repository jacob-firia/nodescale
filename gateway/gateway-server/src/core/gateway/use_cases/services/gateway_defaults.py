# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway database default initialization.

Ensures required gateway database rows exist with sensible defaults.
Called during application startup lifespan.
"""

import logging

from sqlalchemy.orm import Session

from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

log = logging.getLogger(__name__)


def ensure_gateway_settings(db: Session) -> None:
    """
    Ensure gateway settings row exists with defaults.

    Called once during application startup. This is the ONLY place
    where GatewaySettings are created. All API endpoints can assume
    the settings row exists.

    Args:
        db: Database session
    """
    settings = db.query(GatewaySettingsModel).first()

    if not settings:
        log.info("Initializing default gateway settings...")
        settings = GatewaySettingsModel()
        db.add(settings)
        db.commit()
        log.info("Gateway settings initialized with defaults")
    else:
        log.debug("Gateway settings already exist")


def seed_development_location(db: Session, lat: float | None, lng: float | None) -> None:
    """Store a development site location when the gateway has none.

    A gateway with no stored location reports it as not set, and a service that
    fetches data for the site (its local conditions, say) has nowhere to fetch for, so
    a gateway on the mock network would start with that data missing. The
    local launcher passes an explicit development location here at startup;
    it is stored as an ordinary setting, so every reader sees a real stored
    value rather than a fallback. Called with no location (every deployed
    gateway), this does nothing, and it never replaces a stored location.
    """
    if lat is None or lng is None:
        return
    settings = db.query(GatewaySettingsModel).first()
    if settings is None or (settings.gateway_lat is not None and settings.gateway_lng is not None):
        return
    settings.gateway_lat = lat
    settings.gateway_lng = lng
    db.commit()
    log.info("Stored the development site location (%s, %s)", lat, lng)
