# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway feature business logic."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Optional

import pytz

from src.core.gateway.use_cases.schemas.gateway_schemas import ServiceStatus
from src.core.shared.health import DOWN as HEALTH_DOWN
from src.core.shared.health import OK as HEALTH_OK
from src.core.shared.health import UNKNOWN as HEALTH_UNKNOWN

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from src.core.gateway.ports import RCPManagerPort
    from src.core.gateway.status_rows import StatusRow

log = logging.getLogger(__name__)


@dataclass
class GatewayConfig:
    """Gateway location and timezone configuration.

    ``lat`` / ``lng`` are the stored site location, or None when no one has
    set it. There is no fallback place: a gateway that invented coordinates
    would report another site's data as this one's.
    """

    lat: Optional[float]
    lng: Optional[float]
    timezone: str
    site_name: str

    @property
    def location_set(self) -> bool:
        """Whether someone has set the site location."""
        return self.lat is not None and self.lng is not None


class GatewayConfigService:
    """Business logic for gateway configuration management."""

    @staticmethod
    def validate_timezone(timezone_str: str) -> bool:
        """Validate IANA timezone name.

        Returns:
            True if valid IANA timezone, False otherwise.
        """
        if not timezone_str:
            return False
        return timezone_str in pytz.all_timezones

    @staticmethod
    def validate_coordinates(lat: float, lng: float) -> tuple[bool, Optional[str]]:
        """Validate latitude and longitude with type checking.

        Delegates to rules layer pure function for the actual validation.

        Returns:
            Tuple of (is_valid, error_message).
        """
        from src.core.gateway.rules import validate_coordinates

        return validate_coordinates(lat, lng)

    @staticmethod
    def get_default_config(settings: Any) -> GatewayConfig:
        """Get default configuration from settings.

        The location has no default: an unset location stays unset.

        Args:
            settings: Application settings instance.

        Returns:
            Default gateway configuration.
        """
        return GatewayConfig(
            lat=None,
            lng=None,
            timezone="UTC",
            site_name=settings.DEV_GATEWAY_SITE_NAME,
        )

    @staticmethod
    def merge_with_defaults(
        stored_lat: Optional[float],
        stored_lng: Optional[float],
        stored_tz: Optional[str],
        stored_site_name: Optional[str],
        defaults: GatewayConfig,
    ) -> GatewayConfig:
        """Merge stored values with defaults.

        Args:
            stored_lat: Database latitude value.
            stored_lng: Database longitude value.
            stored_tz: Database timezone value.
            stored_site_name: Database site name value.
            defaults: Default configuration fallback.

        Returns:
            Merged configuration preferring stored over defaults. The location
            is the stored pair or no location at all, never half of each.
        """
        location_set = stored_lat is not None and stored_lng is not None
        return GatewayConfig(
            lat=stored_lat if location_set else defaults.lat,
            lng=stored_lng if location_set else defaults.lng,
            timezone=stored_tz if stored_tz else defaults.timezone,
            site_name=stored_site_name if stored_site_name else defaults.site_name,
        )


class Gateway:
    """Gateway status management.

    Manages gateway status: uptime, the mesh link, each radio's RCP service
    and the status rows the packs add (``PackRegistration.status_rows``).

    The RCP and status-row probes block: each RCP manager's Docker, systemd
    or ``ot-daemon`` query, and whatever a pack's probe asks. ``run_probes``
    runs them in worker threads, and every status read returns what the last
    probe found, so no read waits on one. Until a probe first answers, its
    status is ``unavailable``.
    """

    PROBE_INTERVAL_SECONDS: float = 10

    def __init__(
        self,
        start_time: datetime,
        *,
        rcp_managers: "Mapping[str, RCPManagerPort | None]",
        status_rows: "Sequence[StatusRow]" = (),
    ):
        """Initialize gateway status manager.

        Args:
            start_time: Gateway startup timestamp.
            rcp_managers: Each of the gateway's radios, by id, with the RCP
                manager of the mesh it runs, or ``None`` for a radio that is
                off. Each radio has its own ``mesh.rcp.<radio>`` health row.
            status_rows: The rows the packs add to the network status, each
                with the probe that reports it.
        """
        self.start_time = start_time

        self._rcp_managers = dict(rcp_managers)
        self._rcp_status: dict[str, str] = {}
        self._status_rows = tuple(status_rows)
        self._row_status: dict[str, str] = {}

    async def run_probes(self) -> None:
        """Probe each status row and each running radio's RCP every ``PROBE_INTERVAL_SECONDS``."""
        while True:
            try:
                await self.refresh_probes()
            except Exception:
                log.exception("Gateway status probes failed; keeping the last statuses")
            await asyncio.sleep(self.PROBE_INTERVAL_SECONDS)

    async def refresh_probes(self) -> None:
        """Run every status probe once, each in a worker thread, and keep what it reports."""
        running = [radio for radio, manager in self._rcp_managers.items() if manager is not None]
        rows, rcp = await asyncio.gather(
            asyncio.gather(*(asyncio.to_thread(self._check_status_row, row) for row in self._status_rows)),
            asyncio.gather(*(asyncio.to_thread(self._check_rcp_service, radio) for radio in running)),
        )
        for row, status in zip(self._status_rows, rows, strict=True):
            previous = self._row_status.get(row.key)
            if previous is not None and status != previous:
                log.info("Status row %s changed: %s → %s", row.key, previous, status)
            self._row_status[row.key] = status
        self._rcp_status.update(zip(running, rcp, strict=True))

    def get_status(self, mesh_online: bool) -> dict[str, Any]:  # noqa: FBT001
        """Get comprehensive gateway status.

        Args:
            mesh_online: Whether mesh network is online.

        Returns:
            Dict containing uptime, time and network status. The location,
            time zone and site name are the stored configuration, which the
            status query adds.
        """
        network_status = self._get_network_status(mesh_online)
        uptime = self._get_uptime()

        return {
            "uptime": uptime,
            "time_zone": "UTC",  # Overwritten by router with actual config
            "network_status": network_status,
        }

    def _get_network_status(self, mesh_online: bool) -> dict[str, str]:  # noqa: FBT001
        """Get network connectivity status.

        Args:
            mesh_online: Whether mesh network is online.

        Returns:
            Dict with the mesh status and each status row's last state. Each
            radio's RCP is its mesh's (``rcp_health``).
        """
        return {
            "mesh": "online" if mesh_online else "offline",
            **{row.key: self._row_status.get(row.key, ServiceStatus.UNAVAILABLE.value) for row in self._status_rows},
        }

    def status_row_health(self, key: str) -> tuple[str, str | None]:
        """One status row's last state as a component health row, by the pack's mapping.

        A pull row: a pack's probe exposes a state but gives the core no
        transition to hook. It reads the state the last probe found, so
        reading it on every health request costs nothing.
        """
        for row in self._status_rows:
            if row.key == key and row.health is not None:
                return row.health(self._row_status.get(key, ServiceStatus.UNAVAILABLE.value))
        return HEALTH_UNKNOWN, "no_such_row"

    @property
    def health_rows(self) -> list[tuple[str, str]]:
        """Each status row the health report carries: its health row's name and its key."""
        return [(component, row.key) for row in self._status_rows if (component := row.health_component) is not None]

    @property
    def radios(self) -> list[str]:
        """The gateway's radios, by id, whether or not each runs a mesh."""
        return list(self._rcp_managers)

    def rcp_health(self, radio: str) -> tuple[str, str | None]:
        """One radio's RCP (radio co-processor) service state, for the health registry.

        A pull row for the same reason as a status row: the RCP managers
        expose a status probe and counters, with no observer seam. Pushing
        one would also mean the mesh slice reporting into shared health,
        which ``mesh_slice_isolation`` holds apart.

        A radio that is off is UNKNOWN (``radio_off``): it is not asked to do
        anything, so it is no bad news. ``unavailable`` maps to UNKNOWN too:
        the probe itself failed, which proves nothing about the radio.
        """
        if self._rcp_managers.get(radio) is None:
            return HEALTH_UNKNOWN, "radio_off"
        status = self._rcp_status.get(radio, ServiceStatus.UNAVAILABLE.value)
        if status == ServiceStatus.ACTIVE.value:
            return HEALTH_OK, None
        if status == ServiceStatus.INACTIVE.value:
            return HEALTH_DOWN, "service_inactive"
        return HEALTH_UNKNOWN, "probe_unavailable"

    def _get_uptime(self) -> float:
        """Get uptime in seconds.

        Returns:
            Seconds since gateway startup.
        """
        return (datetime.now(UTC) - self.start_time).total_seconds()

    def _check_rcp_service(self, radio: str) -> str:
        """Check one radio's RCP service/container status.

        Returns:
            'active', 'inactive', or 'unavailable'.
        """
        manager = self._rcp_managers.get(radio)
        if manager is None:
            return "unavailable"
        try:
            return manager.get_status()
        except Exception as e:  # noqa: BLE001
            log.debug("Failed to check RCP status for %s: %s", radio, e)
            return "unavailable"

    @staticmethod
    def _check_status_row(row: "StatusRow") -> str:
        """Run one status row's probe; a probe that raises reads ``unavailable``."""
        try:
            return row.probe()
        except Exception:
            log.exception("Status row %s's probe failed", row.key)
            return ServiceStatus.UNAVAILABLE.value
