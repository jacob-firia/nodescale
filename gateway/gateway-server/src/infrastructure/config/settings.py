# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Core application configuration.

All environment variables and settings are centralized here.
"""

import ipaddress
import logging
import re
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.core.auth.roles import Role
from src.mesh.wire import ALL_NODES, COAP_PORT, REGISTER_PORT

_log = logging.getLogger(__name__)

#: The published dev default Thread network key (COPROC_LINK_THREAD_DEFAULT_KEY in
#: the firmware, OT_DEV_NETWORK_KEY in the openthread image), as hex: a
#: development default anyone can join with, never a credential.
DEV_THREAD_NETWORK_KEY = "6ba0785efbf6c9a9156e2d153ba2faab"


def get_version(product: str | None = None) -> str:
    """The gateway software version: the installed version of the Python
    distribution the running product's image installs.

    Each installed product catalog names that distribution for its products
    (``src.infrastructure.config.products``), so the framework never names a
    product's distribution and renaming its import package cannot change the
    version a gateway reports. ``product`` defaults to ``GATEWAY_PRODUCT``; with no
    product named, the installed products' distribution is used when they all
    share one. With no product installed beside it, the only product is the
    reference application, whose distribution is the framework's own. Reads
    the ``.dist-info`` that installation writes (uv sync, uv run, pip
    install), so a bare source copy, an unknown product or products that
    disagree give ``"unknown"``.
    """
    import os
    from importlib.metadata import PackageNotFoundError, version

    from src.infrastructure.config.products import product_distribution, product_ids

    named = product or os.environ.get("GATEWAY_PRODUCT") or None
    distribution: str | None
    if named is not None:
        distribution = product_distribution(named)
    else:
        shared = {product_distribution(p) for p in product_ids()}
        distribution = shared.pop() if len(shared) == 1 else None
    if distribution is None:
        return "unknown"
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "unknown"


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    All settings use flat naming with prefixes:
    - MESH_* - Mesh network settings
    - DB_* - Database settings
    - API_* - API server settings
    - DEV_* - Development settings
    - AUTH_* - Authentication settings
    - WSBRD_* - Wi-SUN border router (wsbrd) file locations
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # === Mesh Network Settings (MESH_*) ===
    MESH_COAP_PORT: int = COAP_PORT
    MESH_UDP_PORT: int = REGISTER_PORT
    MESH_OFFLINE_TIMEOUT: int = 180
    MESH_FGET_MAX_RETRIES: int = 3  # Consecutive fget failures before cooldown
    MESH_FGET_COOLDOWN_SEC: int = 300  # fget cooldown window in seconds
    MESH_AUTO_START_LOOPS: bool = True  # Disable to prevent poll/advertise background loops (for testing)
    MESH_SEED_FROM_ROUTING_GRAPH: bool = True  # Add routed-but-unregistered nodes from wsbrd's graph

    # The per-node stuck classifier. Every knob the code reads must be declared
    # here: `extra="ignore"` above silently swallows an env var with no field, so
    # a `getattr(settings, ...)` with a default is not a knob — it is a constant
    # that looks like one.
    MESH_NODE_STUCK_THRESHOLD_SEC: float = 60.0  # Stuck longer than this: reported as awaiting rejoin

    # The group the 2112 advertisement goes to. Each mesh sends its own, by
    # its own interface and from its own source address (the border router's
    # ``interface`` and ``advertise_source``).
    MESH_ADVERTISE_GROUP: str = ALL_NODES

    # A two-radio gateway's radio files (deploy/radio/radio-config.sh): set, the gateway
    # runs a mesh on each radio whose file names a protocol, and BORDER_ROUTER
    # is not read. Unset (a single-radio gateway, a laptop), it runs the one mesh BORDER_ROUTER
    # names. Resolved in src/mesh/border_router/factory.py.
    RADIO_DIR: str | None = None

    # A two-radio gateway's radio images and the host's records of what each radio was
    # last flashed with (/opt/gateway/firmware, mounted read-only). Set, a
    # protocol change that needs another image leaves the
    # radio's services to the host, which flashes it; unset, the gateway
    # restarts them itself.
    RADIO_FIRMWARE_DIR: str | None = None

    # Which mesh border router a gateway without radio files runs: wsbrd
    # (Wi-SUN), openthread (Thread) or mock (the in-memory fleet). A fact about
    # this box's radio, so it is per gateway: unset means the running product's
    # default (a Wi-SUN product: wsbrd, demo: mock), except that a start with
    # DEV_ENABLE_DEV_ENDPOINTS on runs the mock mesh.
    BORDER_ROUTER: Literal["wsbrd", "openthread", "mock"] | None = None

    # Where the OpenThread radio service is. The defaults are its deployment
    # (deploy/openthread/compose.thread.yml): the ot-daemon control socket shared into
    # this container, the radio's container (restarted to reset the radio, and
    # its log tailed), the host command that pulses the RCP's reset line when
    # there is no container, and the fixed gateway address the service pins on
    # wpan0 (OT_GATEWAY_ADDRESS), which the advertisement is sent from because
    # nodes register back to its source.
    OPENTHREAD_CTL_SOCKET: str = "/run/openthread/openthread-wpan0.sock"
    OPENTHREAD_CONTAINER: str = "openthread"
    OPENTHREAD_RCP_RESET_COMMAND: str = "/usr/local/bin/rcp-reset.sh"
    OPENTHREAD_GATEWAY_ADDRESS: str = "fdde:ad00:beef::1"
    # The published Thread network key that node firmware built with its
    # defaults carries, as 32 hex digits: the openthread image's
    # OT_DEV_NETWORK_KEY by default. The site-join command warns when the network uses
    # it, since anyone in radio range can join with it. A product whose nodes
    # carry a default key of its own names that key here.
    OPENTHREAD_DEV_NETWORK_KEY: str = DEV_THREAD_NETWORK_KEY

    # The shape the mock mesh draws when BORDER_ROUTER resolves to mock: a
    # Wi-SUN tree (the default, and what every dev flow draws) or a Thread
    # partition (routers with children, link readings on every uplink, a stale
    # uplink and a router that did not answer), so the site map can be driven
    # in Thread shape on a laptop with no radio.
    MOCK_MESH_TECHNOLOGY: Literal["wisun", "thread"] = "wisun"

    @field_validator("RADIO_DIR", "RADIO_FIRMWARE_DIR", mode="before")
    @classmethod
    def empty_radio_dir_is_unset(cls, v: object) -> object:
        """An empty RADIO_DIR or RADIO_FIRMWARE_DIR (compose's unset interpolation) means none."""
        return None if v == "" else v

    @field_validator("BORDER_ROUTER", mode="before")
    @classmethod
    def empty_border_router_is_unset(cls, v: object) -> object:
        """Read an empty BORDER_ROUTER as unset.

        Compose interpolates an unset ``${BORDER_ROUTER}`` to ``""``; that means
        "use the product default", not a border router called "".
        """
        return None if v == "" else v

    @field_validator("MOCK_MESH_TECHNOLOGY", mode="before")
    @classmethod
    def empty_mock_mesh_technology_is_default(cls, v: object) -> object:
        """An empty value (compose's unset interpolation) is the Wi-SUN default."""
        return "wisun" if v in ("", None) else v

    @field_validator("MESH_ADVERTISE_GROUP", mode="before")
    @classmethod
    def advertise_group_is_ipv6_multicast(cls, v: object) -> object:
        """An empty group is the default; anything else must be IPv6 multicast."""
        if v in ("", None):
            return ALL_NODES
        try:
            group = ipaddress.IPv6Address(str(v))
        except ValueError as exc:
            raise ValueError(f"not an IPv6 address: {v!r}") from exc
        if not group.is_multicast:
            raise ValueError(f"{v!r} is not an IPv6 multicast group")
        return str(group)

    @field_validator("OPENTHREAD_DEV_NETWORK_KEY", mode="before")
    @classmethod
    def thread_key_is_16_bytes(cls, v: object) -> object:
        """An empty key is the default; anything else must be 32 hex digits."""
        if v in ("", None):
            return DEV_THREAD_NETWORK_KEY
        if not isinstance(v, str) or not re.fullmatch(r"[0-9a-fA-F]{32}", v):
            raise ValueError("a Thread network key is 32 hex digits")
        return v.lower()

    @field_validator("OPENTHREAD_GATEWAY_ADDRESS", mode="before")
    @classmethod
    def gateway_address_is_ipv6_unicast(cls, v: object) -> object:
        """An empty address is the default; anything else must be an IPv6 unicast address."""
        if v in ("", None):
            return "fdde:ad00:beef::1"
        try:
            source = ipaddress.IPv6Address(str(v))
        except ValueError as exc:
            raise ValueError(f"not an IPv6 address: {v!r}") from exc
        if source.is_multicast or source.is_unspecified:
            raise ValueError(f"{v!r} cannot be a source address")
        return str(source)

    @field_validator("MESH_COAP_PORT", "MESH_UDP_PORT", "API_PORT")
    @classmethod
    def validate_port(cls, v: int) -> int:
        """Validate port numbers are within valid range.

        Args:
            v: Port number to validate.

        Returns:
            Validated port number.

        Raises:
            ValueError: If port is outside 1-65535 range.
        """
        if not 0 <= v <= 65535:
            raise ValueError(f"Port must be between 0 and 65535, got {v}")
        return v

    @field_validator(
        "MESH_OFFLINE_TIMEOUT",
        "MESH_FGET_MAX_RETRIES",
        "MESH_FGET_COOLDOWN_SEC",
    )
    @classmethod
    def validate_mesh_positive(cls, v: int) -> int:
        """Validate mesh timing values are positive integers.

        Args:
            v: Timing value in seconds to validate.

        Returns:
            Validated timing value.

        Raises:
            ValueError: If value is not positive.
        """
        if v <= 0:
            raise ValueError(f"Value must be positive, got {v}")
        return v

    # === Database Settings (DB_*) ===
    DB_URL: str = "sqlite:///iot_gateway.db"

    @field_validator("DB_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """Validate database URL has supported scheme.

        Args:
            v: Database URL to validate.

        Returns:
            Validated database URL.

        Raises:
            ValueError: If URL doesn't start with supported prefix.
        """
        valid_prefixes = ("sqlite://", "postgresql://", "mysql://", "mariadb://")
        if not any(v.startswith(prefix) for prefix in valid_prefixes):
            raise ValueError(f"Invalid database URL format: {v}")
        return v

    # === API Settings (API_*) ===
    # The address the server listens on. The loopback by default: on a gateway the proxy in front
    # of it is the only way in. A machine that must reach the server directly sets another.
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000
    API_CORS_ORIGINS: str = ""
    # The built web app the gateway serves. Empty: web-build/ beside src/, where
    # an image puts it. A product whose project sits apart from the framework's
    # names its own.
    API_WEB_BUILD_DIR: str = ""

    def get_cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list.

        Returns:
            List of origin URLs with whitespace trimmed.
            Empty list if API_CORS_ORIGINS is empty.
        """
        if not self.API_CORS_ORIGINS:
            return []
        return [origin.strip() for origin in self.API_CORS_ORIGINS.split(",") if origin.strip()]

    #: Addresses allowed to assert an operator identity via ``X-Cloud-User``.
    #:
    #: The cloud backend reaches a gateway from one known address, so the
    #: trust boundary for the trusted-header pattern is "this request really
    #: came from that address".
    #: ``request.client.host`` is the value compared against this list; see
    #: ``src/api/peer.py`` for why that value is unforgeable on both the
    #: Caddy path and the direct ``:8080`` path.
    #:
    #: Deliberately does **not** include loopback. Caddy's ``forward_auth`` on
    #: ``/cloud-config*`` re-issues the caller's headers to this server, so a
    #: loopback entry would let a tunnel-reachable client mint a cloud identity
    #: against the admin sidecar gate.
    #:
    #: Empty string ⇒ no origin is trusted ⇒ ``X-Cloud-User`` is ignored
    #: everywhere (fails closed). The default: a gateway trusts no cloud until
    #: its image or its operator names one.
    API_CLOUD_TRUSTED_ORIGINS: str = ""

    #: The role a request carrying a trusted ``X-Cloud-User`` holds. The
    #: header names who the operator is; how far a cloud is trusted is the
    #: gateway's call, so the default is the least.
    API_CLOUD_USER_ROLE: Literal["viewer", "operator", "owner"] = "viewer"

    def cloud_user_role(self) -> Role:
        """``API_CLOUD_USER_ROLE`` as a role."""
        return Role(self.API_CLOUD_USER_ROLE)

    def get_cloud_trusted_origins(self) -> frozenset[str]:
        """Parse the comma-separated cloud-origin allowlist.

        Returns:
            Set of trusted peer addresses; empty if none are configured.
        """
        if not self.API_CLOUD_TRUSTED_ORIGINS:
            return frozenset()
        return frozenset(origin.strip() for origin in self.API_CLOUD_TRUSTED_ORIGINS.split(",") if origin.strip())

    #: What a trusted cloud request without ``X-Cloud-Role`` gets. ``False``
    #: (the default): ``API_CLOUD_USER_ROLE``, so a cloud that sends no roles
    #: keeps what the gateway grants it. ``True``: ``viewer`` (fail closed), for
    #: a gateway whose trusted clouds all send roles.
    #: A present but unknown role is always ``viewer``, whatever this says.
    API_CLOUD_ROLE_REQUIRED: bool = False

    # === Development Settings (DEV_*) ===
    DEV_LOG_LEVEL: str = "INFO"
    DEV_ENABLE_RELOAD: bool = False
    DEV_DISABLE_AUTH: bool = False
    DEV_RCP_USE_CONTAINER: bool | None = None
    DEV_GATEWAY_SITE_NAME: str = ""  # Empty = use hardware ID
    # A development site location, stored at startup only when the gateway has
    # none (a local dev entry point sets it). Never set on a device: a deployed gateway's
    # location is a commissioning setting, and an unset one is reported as
    # "not set", never filled in.
    DEV_SEED_SITE_LAT: float | None = None
    DEV_SEED_SITE_LNG: float | None = None
    DEV_USE_MOCK_FIRMWARE: bool = False  # Use in-memory mock firmware provider
    DEV_ENABLE_DEV_ENDPOINTS: bool = False  # Enable /api/v1/dev/* endpoints for testing
    DEV_MOCKNET_DEFAULT_SCENARIO: str = "large_fleet"  # Default scenario for in-process MockNet
    DEV_MOCKNET_CONTROL_PORT: int = 8888  # Control plane port for in-process MockNet
    DEV_MOCKNET_AUTOSTART: bool = False  # Start the in-process MockNet at startup (mock-mesh entry points opt in)
    # Skip RCPHealthMonitor entirely. For deployments whose mesh is the mock
    # fleet (src/cli/serve/run.py defaults this on when it serves the mock
    # mesh): there is no radio and no docker-proxy, so the monitor would
    # retry-loop forever. Default False keeps device/e2e behavior unchanged.
    DEV_DISABLE_RCP_HEALTH_MONITOR: bool = False
    # The agent host to hand /mcp to, for a machine where this server answers the console's port
    # itself, with no reverse proxy in front (`make demo`): http://127.0.0.1:8090, say. Empty: no
    # /mcp route here. A gateway leaves it empty: caddy sends /mcp to the agent host before a
    # request reaches this server.
    DEV_AGENT_HOST_URL: str = ""

    @field_validator("DEV_SEED_SITE_LAT", "DEV_SEED_SITE_LNG", mode="before")
    @classmethod
    def empty_seed_location_is_unset(cls, v: object) -> object:
        """An empty value means no development location, not a parse error."""
        return None if v == "" else v

    @field_validator("DEV_SEED_SITE_LAT")
    @classmethod
    def validate_latitude(cls, v: float | None) -> float | None:
        """Validate latitude is within valid range.

        Args:
            v: Latitude value to validate.

        Returns:
            Validated latitude.

        Raises:
            ValueError: If latitude is outside -90 to 90 range.
        """
        if v is not None and not -90 <= v <= 90:
            raise ValueError(f"Latitude must be between -90 and 90, got {v}")
        return v

    @field_validator("DEV_SEED_SITE_LNG")
    @classmethod
    def validate_longitude(cls, v: float | None) -> float | None:
        """Validate longitude is within valid range.

        Args:
            v: Longitude value to validate.

        Returns:
            Validated longitude.

        Raises:
            ValueError: If longitude is outside -180 to 180 range.
        """
        if v is not None and not -180 <= v <= 180:
            raise ValueError(f"Longitude must be between -180 and 180, got {v}")
        return v

    # === Authentication Settings (AUTH_*) ===
    AUTH_USERS_FILE: str = "users.json"

    # Cloud-signed offline session assertions.
    #
    # Kill switch for the whole lane, so an operator who wants it gone can turn
    # it off here without waiting for a release.
    AUTH_ASSERTION_ENABLED: bool = True
    # The keyset a product's image ships for the cloud it trusts. Empty (the
    # framework's default): the gateway trusts no outside issuer.
    AUTH_ASSERTION_IMAGE_KEYSET_FILE: str = ""
    # Optional operator-supplied keyset merged OVER the image's, keyed by kid.
    # How an enrolled gateway learns its cloud's key without an image build, and
    # how a developer points a local gateway at a throwaway test key.
    AUTH_ASSERTION_KEYSET_FILE: str = ""
    # The issuer a key in either keyset file may sign for when its entry names
    # none. Empty: such a key is not trusted.
    AUTH_ASSERTION_ISSUER: str = ""
    # Where the gateway keeps its own signing keys and its agent token revocations.
    # Empty: a "keys" folder beside AUTH_USERS_FILE, so auth state stays together.
    AUTH_KEYS_DIR: str = ""
    # Tolerance on the assertion validity window, in seconds. Gateways keep time
    # over NTP through a customer network; a minute of drift must not read as an
    # authentication failure. Applied to exp/nbf only, never iat.
    AUTH_ASSERTION_LEEWAY_SECONDS: int = 60
    # The first part of the name a person's agent host keeps this gateway
    # under (`<prefix>-<site>`, served with each new agent key): the product's
    # name. 1 to 16 lower-case letters, digits and dashes, starting with a
    # letter; the server refuses to start with anything else.
    AGENT_SERVER_PREFIX: str = "nodescale"

    @field_validator("AGENT_SERVER_PREFIX", mode="before")
    @classmethod
    def agent_server_prefix_is_a_short_slug(cls, v: object) -> object:
        """An empty prefix is the default; anything else must be a short lower-case slug."""
        if v in ("", None):
            return "nodescale"
        if not isinstance(v, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,15}", v):
            raise ValueError("AGENT_SERVER_PREFIX is 1 to 16 lower-case letters, digits and dashes, from a letter")
        return v

    # === Misc ===
    SW_VERSION: str = Field(default_factory=get_version)
    MEMORY_BUDGET_MB: int = 256  # Memory watchdog threshold; process is restarted if RSS exceeds this
    # Per-service budget during shutdown. A service that overruns it is logged
    # CRITICAL with its live task stacks and abandoned, so one stuck background
    # loop cannot stop the database and mesh from being closed.
    SERVICE_STOP_TIMEOUT_S: float = 5.0
    # How often gateway-server resends its whole alarm state to the cloud as a
    # backup to the change-only alarm lines, measured from the last resend of
    # any kind. 0 switches the timer off; resends the cloud asks for still run.
    ALARM_RESEND_INTERVAL_S: int = 3600

    # The folders holding each installed pack's <id>/pack.yaml, read for its agent topics,
    # separated by os.pathsep. Empty: the framework's own packs/ folders. The image copies every
    # pack to /app/packs; a product run from source names its own packs/ here.
    PACKS_ROOT: str = ""

    # === Firmware Update Settings (FIRMWARE_*) ===
    # Per-rollout timeouts/retries/concurrency are NOT env-configured — they come
    # from CreateRolloutRequest (FE-supplied) and the dynamic FirmwareSettings JSON
    # at FIRMWARE_SETTINGS_PATH (read each orchestration tick): the environment
    # holds only what a deployment fixes, never what an operator tunes.
    FIRMWARE_TFTP_ROOT: str = "/srv/tftp"
    FIRMWARE_MAX_UPLOAD_SIZE_MB: int = 50
    FIRMWARE_MAX_STORED_PER_PROCESSOR: int = 10
    FIRMWARE_MIN_DISK_MARGIN_MB: int = 50
    # The operator-saved rollout settings file. Relative by default, so a
    # development server keeps it beside its database. On a gateway it must sit
    # on the gateway-data volume, or a deploy that replaces the container loses
    # it: the image sets /data/firmware_settings.json, and the device compose
    # file states the same path. The save never creates the folder.
    FIRMWARE_SETTINGS_PATH: str = "firmware_settings.json"

    # === Outbound connector (CONNECTOR_*) ===
    # The owner's receiver settings (URL, bearer token), mode 0600; the queue sits beside it.
    # On a gateway it belongs on the data volume: the image sets /data/connector.json.
    CONNECTOR_SETTINGS_PATH: str = "connector.json"
    # Accept an http:// receiver URL (a development receiver); https:// otherwise.
    CONNECTOR_ALLOW_HTTP: bool = False

    # === Wi-SUN border router files (WSBRD_*) ===
    # wsbrd's folders on the host (/opt/gateway/wsbrd/...), mounted into
    # gateway-server by deploy/compose.yml at these paths.
    # config holds wsbrd.conf, the network name and size the radio starts with.
    # storage is wsbrd's own state; its br-info file names the network that
    # state belongs to, and wsbrd refuses to start under any other name.
    # backup is for copies of both, taken before gateway-server changes either.
    # A missing config folder (a gateway whose compose file predates the mount)
    # reads as "not mounted", never as an error.
    WSBRD_CONFIG_DIR: str = "/wsbrd/config"
    WSBRD_STORAGE_DIR: str = "/wsbrd/storage"
    WSBRD_BACKUP_DIR: str = "/wsbrd/backup"

    # === System Update Settings (UPDATER_*, REGISTRY_*) ===
    UPDATER_URL: str = "http://localhost:8080"
    UPDATER_TOKEN: str = ""  # must be set via env var

    # === Tag-driven Identify LED (TAG_LED_*) ===
    # Eager orchestrator that drives node.do_id from BLE asset-tag sightings.
    # See src/core/asset_tags/use_cases/services/tag_identify_orchestrator.py.
    TAG_LED_ENABLE: bool = True  # Master gate; on by default — set to False to disable.
    TAG_LED_RSSI_FLOOR_DBM: int = -85  # Ignore observations weaker than this.
    TAG_LED_HYSTERESIS_DBM: int = 5  # Candidate must beat incumbent by this margin.
    TAG_LED_STALE_OBS_SEC: int = 30  # Drop observations older than this for closest-pick.
    TAG_LED_DEBOUNCE_SEC: int = 5  # Min interval between LED writes per node.

    # === Tag Demo Mode (TAG_DEMO_MODE) ===
    TAG_DEMO_MODE: bool = False  # Enable injected simulated tag sightings (demo/QA only)

    @field_validator("TAG_LED_RSSI_FLOOR_DBM")
    @classmethod
    def validate_rssi_floor(cls, v: int) -> int:
        """RSSI floor must be a negative dBm value (BLE RSSI is always negative)."""
        if v >= 0:
            raise ValueError(f"TAG_LED_RSSI_FLOOR_DBM must be negative, got {v}")
        return v

    @field_validator("TAG_LED_HYSTERESIS_DBM")
    @classmethod
    def validate_hysteresis(cls, v: int) -> int:
        """Hysteresis must be non-negative; 0 disables hysteresis (greedy reassignment)."""
        if v < 0:
            raise ValueError(f"TAG_LED_HYSTERESIS_DBM must be >= 0, got {v}")
        return v

    @field_validator("TAG_LED_STALE_OBS_SEC", "TAG_LED_DEBOUNCE_SEC")
    @classmethod
    def validate_tag_led_intervals(cls, v: int) -> int:
        """Interval/timeout fields must be positive seconds."""
        if v <= 0:
            raise ValueError(f"Value must be positive, got {v}")
        return v

    @model_validator(mode="after")
    def warn_missing_secrets(self) -> "Settings":
        """Warn at startup when secret fields are not configured."""
        if self.UPDATER_URL and not self.UPDATER_TOKEN:
            _log.warning(
                "UPDATER_TOKEN is not set — system update requests will be unauthenticated. "
                "Set UPDATER_TOKEN in .env or environment."
            )
        return self


# Singleton pattern
_settings_instance: Settings | None = None


def get_settings() -> Settings:
    """Get singleton settings instance.

    Returns:
        Application settings loaded from environment variables.
    """
    global _settings_instance
    if _settings_instance is None:
        _settings_instance = Settings()
    return _settings_instance


def reset_settings() -> None:
    """Reset settings singleton (for testing)."""
    global _settings_instance
    _settings_instance = None
