# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""GatewaySettingsService — single read-modify-commit gateway around GatewaySettingsModel.

All gateway settings handlers (HTTP, dev tooling, lifespan) write through this
service so the ORM row is touched in exactly one place.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy.orm import Session

    from src.core.gateway.display_units import DisplayUnitSetting

from src.core.gateway.use_cases.schemas.gateway_schemas import (
    CoreGatewaySettingsResponse,
    GatewaySettingsUpdateRequest,
)
from src.core.gateway.use_cases.services.gateway_service import GatewayConfig, GatewayConfigService
from src.core.gateway.use_cases.services.site_location_listeners import SiteLocationChange, SiteLocationListeners
from src.core.shared.generation_cache import GenerationCache
from src.infrastructure.config import get_settings
from src.infrastructure.persistence.models.gateway_models import GatewaySettingsModel

log = logging.getLogger(__name__)


class GatewaySettingsNotInitializedError(Exception):
    """Gateway settings row missing — should never happen at runtime."""


class GatewaySettingsValidationError(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


# The flag below is read on every poll reply and on several read routes, and
# the service that reads it is request-scoped — a new instance per request — so
# the memo has to outlive any one of them. Thirty seconds is the backstop for a
# write this process cannot see (another worker, or the database edited
# directly); ordinary edits invalidate it immediately.
_VIEW_MODEL_FLAG_CACHE: GenerationCache[bool] = GenerationCache(max_age_s=30.0)


def view_model_flag_cache() -> GenerationCache[bool]:
    """The memo behind ``get_view_model_cache_enabled``.

    Exposed so tests can reset it — it is process-wide, so state would
    otherwise leak between them.
    """
    return _VIEW_MODEL_FLAG_CACHE


class GatewaySettingsService:
    """Single owner of GatewaySettingsModel reads/writes."""

    def __init__(self, db: Session, *, location_listeners: Optional[SiteLocationListeners] = None) -> None:
        """``location_listeners`` hear every committed change to the site location.

        The service lives for one request; the listeners belong to the app,
        so the composition root passes the same instance to every request.
        ``None`` (a read-only use, a test) notifies no one.
        """
        self._db = db
        self._location_listeners = location_listeners

    def _location_saved(self, old: tuple[Optional[float], Optional[float]], row: GatewaySettingsModel) -> None:
        """Notify the listeners if the committed location differs from ``old``.

        Called after the commit, so a listener that reads the location back
        sees the new one. An unchanged save tells no one: re-saving the same
        place must not repeat a provider lookup that costs an API call.
        """
        new = (row.gateway_lat, row.gateway_lng)
        if self._location_listeners is None or new == old or new[0] is None or new[1] is None:
            return
        self._location_listeners.notify(SiteLocationChange(old_lat=old[0], old_lng=old[1], lat=new[0], lng=new[1]))

    def _row(self) -> GatewaySettingsModel:
        row = self._db.query(GatewaySettingsModel).first()
        if row is None:
            raise GatewaySettingsNotInitializedError("Gateway settings not initialized")
        return row

    def get_merged_config(self) -> GatewayConfig:
        row = self._row()
        settings = get_settings()
        defaults = GatewayConfigService.get_default_config(settings)
        return GatewayConfigService.merge_with_defaults(
            row.gateway_lat,
            row.gateway_lng,
            row.gateway_timezone,
            row.site_name,
            defaults,
        )

    def get_full_settings(self) -> CoreGatewaySettingsResponse:
        """The core's settings; the route validates them into the product's composed model."""
        row = self._row()
        config = self.get_merged_config()
        return CoreGatewaySettingsResponse(
            gateway_lat=config.lat,
            gateway_lng=config.lng,
            location_set=config.location_set,
            gateway_timezone=config.timezone,
            site_name=config.site_name,
            site_notes=row.site_notes,
            temperature_unit=row.temperature_unit if row.temperature_unit else "C",
            length_unit=row.length_unit if row.length_unit else "m",
            view_model_cache_enabled=bool(row.view_model_cache_enabled),
        )

    def get_gateway_coordinates(self) -> tuple[Optional[float], Optional[float]]:
        row = self._row()
        return row.gateway_lat, row.gateway_lng

    def get_gateway_timezone(self) -> Optional[str]:
        """Raw configured IANA timezone, or None when unset.

        Deliberately NOT merged with defaults: callers (a scheduler that
        runs at local times, say) own their own None->UTC fallback policy and need to
        distinguish configured-UTC from not-configured."""
        row = self._row()
        return row.gateway_timezone

    def update_full(self, body: GatewaySettingsUpdateRequest) -> None:
        row = self._row()
        old_location = (row.gateway_lat, row.gateway_lng)

        lat_provided = body.gateway_lat is not None
        lng_provided = body.gateway_lng is not None
        if lat_provided != lng_provided:
            raise GatewaySettingsValidationError("Both latitude and longitude must be provided together")
        if lat_provided and lng_provided:
            assert body.gateway_lat is not None
            assert body.gateway_lng is not None
            valid, error = GatewayConfigService.validate_coordinates(
                body.gateway_lat,
                body.gateway_lng,
            )
            if not valid:
                raise GatewaySettingsValidationError(error or "Invalid coordinates")
            row.gateway_lat = body.gateway_lat
            row.gateway_lng = body.gateway_lng

        if body.gateway_timezone is not None:
            if not GatewayConfigService.validate_timezone(body.gateway_timezone):
                raise GatewaySettingsValidationError(f"Invalid timezone: {body.gateway_timezone}")
            row.gateway_timezone = body.gateway_timezone

        if body.site_name is not None:
            row.site_name = body.site_name

        if body.temperature_unit is not None:
            if body.temperature_unit not in ("C", "F"):
                raise GatewaySettingsValidationError(f"Invalid temperature unit: {body.temperature_unit}")
            row.temperature_unit = body.temperature_unit

        self._db.commit()
        self._location_saved(old_location, row)

    def update_site_name(self, name: str) -> tuple[str, str]:
        row = self._row()
        old = row.site_name or "GW-001"
        row.site_name = name
        self._db.commit()
        return old, name

    def update_site_notes(self, notes: Optional[str]) -> Optional[str]:
        """Replace the site note and return what was there before.

        Last write wins: this is one shared paragraph (contacts, gate codes,
        "the north access road floods"), not a log, so there is nothing to
        merge and a conflict dialog would be worse than the rare overwrite.

        Blank input stores NULL rather than "". "Nobody has written one" and
        "it is empty" are the same fact for this field, and an empty string
        would make the card render as edited-then-cleared.
        """
        row = self._row()
        old = row.site_notes
        cleaned = (notes or "").strip()
        row.site_notes = cleaned or None
        self._db.commit()
        return old

    def update_location(self, lat: float, lng: float) -> tuple[Optional[float], Optional[float]]:
        row = self._row()
        old_lat, old_lng = row.gateway_lat, row.gateway_lng
        valid, error = GatewayConfigService.validate_coordinates(lat, lng)
        if not valid:
            raise GatewaySettingsValidationError(error or "Invalid coordinates")
        row.gateway_lat = lat
        row.gateway_lng = lng
        self._db.commit()
        self._location_saved((old_lat, old_lng), row)
        return old_lat, old_lng

    def update_timezone(self, tz: str) -> str:
        row = self._row()
        old = row.gateway_timezone or "UTC"
        if not GatewayConfigService.validate_timezone(tz):
            raise GatewaySettingsValidationError(f"Invalid timezone: {tz}")
        row.gateway_timezone = tz
        self._db.commit()
        return old

    def get_pack_display_units(self, units: Sequence[DisplayUnitSetting]) -> dict[str, str]:
        """The site's value of each display unit the packs add, by its field name."""
        return {unit.field: unit.read(self._db) for unit in units}

    def update_display_units(
        self,
        temperature_unit: str,
        length_unit: str,
        *,
        pack_units: Sequence[DisplayUnitSetting] = (),
        pack_values: Mapping[str, str] | None = None,
    ) -> None:
        """Save the core's units and each pack unit in ``pack_values``, all or none.

        Every unit is checked before anything is written, so a bad one leaves
        the stored units as they were.
        """
        row = self._row()
        # Defense-in-depth: the HTTP layer also validates via pattern=, but this service is callable directly.
        if temperature_unit not in ("C", "F"):
            raise GatewaySettingsValidationError(f"Invalid temperature unit: {temperature_unit}")
        if length_unit not in ("m", "ft"):
            raise GatewaySettingsValidationError(f"Invalid length unit: {length_unit}")
        values = dict(pack_values or {})
        writes = []
        for unit in pack_units:
            if unit.field not in values:
                continue
            value = values.pop(unit.field)
            if value not in unit.choices:
                raise GatewaySettingsValidationError(f"Invalid {unit.field.replace('_', ' ')}: {value}")
            writes.append((unit, value))
        if values:
            raise GatewaySettingsValidationError(f"No display unit named {', '.join(sorted(values))}")
        row.temperature_unit = temperature_unit
        row.length_unit = length_unit
        for unit, value in writes:
            unit.save(self._db, value)
        self._db.commit()

    def get_view_model_cache_enabled(self) -> bool:
        """Whether the view-model cache is on.

        Served from a process-wide memo: this guards both the read routes and
        the ingest handlers, so it is consulted once per device on every poll
        cycle. Reading the row each time cost a synchronous SQLite query per
        device per cycle, on the event loop, for a value that changes only when
        an operator edits it — and every writer below invalidates the memo, so
        an edit is visible on the very next read.
        """
        return _VIEW_MODEL_FLAG_CACHE.get(lambda: bool(self._row().view_model_cache_enabled))

    def set_view_model_cache_enabled(self, *, enabled: bool) -> None:
        row = self._row()
        row.view_model_cache_enabled = enabled
        self._db.commit()
        _VIEW_MODEL_FLAG_CACHE.invalidate()
