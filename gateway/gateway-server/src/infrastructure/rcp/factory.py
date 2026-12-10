# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RCP manager + log-source factories.

``create_rcp_manager()`` picks the right control-plane adapter — Docker
(``RCPManagerContainer``) or systemd (``RCPManager``) — by detecting
whether the gateway itself runs inside a container.

``create_rcp_log_source()`` mirrors that decision for the FATAL-monitor
log stream. Today only the Docker path is implemented; the systemd
adapter is a ``NotImplementedError`` stub because no bare-metal install
path exists in ``deploy/`` and gateway-server is always shipped
as a container.

Both ``RCPManager`` and ``RCPManagerContainer`` satisfy ``RCPManagerPort``
(see ``src/core/gateway/ports.py``); both ``DockerProxyRCPLogSource``
and ``SystemdJournalRCPLogSource`` satisfy ``RCPLogSourcePort`` (see
``src/infrastructure/rcp/log_source.py``).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Union

from src.infrastructure.rcp.docker_rcp import RCPManagerContainer
from src.infrastructure.rcp.log_source import (
    RCPLogSourcePort,
    SystemdJournalRCPLogSource,
)
from src.infrastructure.rcp.systemd_rcp import RCPManager

# DockerProxyRCPLogSource is imported lazily inside create_rcp_log_source()
# to keep ``httpx`` out of the static import chain reachable from
# ``src.core``. See the .importlinter ``core_purity`` contract.

log = logging.getLogger(__name__)


def _is_running_in_docker() -> bool:
    """Detect if running inside Docker container.

    Checks multiple indicators:
    1. /.dockerenv file (most Docker containers)
    2. /proc/1/cgroup contains 'docker' (older Docker)
    3. /proc/1/cgroup contains 'containerd' (modern Docker)

    Returns:
        True if running in Docker, False otherwise
    """
    # Check for .dockerenv file (most reliable indicator)
    if Path("/.dockerenv").exists():
        log.debug("Detected Docker environment via /.dockerenv")
        return True

    # Check cgroup for container indicators
    try:
        with Path("/proc/1/cgroup").open() as f:
            content = f.read()
            if "docker" in content or "containerd" in content:
                log.debug("Detected Docker environment via /proc/1/cgroup")
                return True
    except (FileNotFoundError, PermissionError):
        # /proc/1/cgroup not available (non-Linux or permission denied)
        pass

    log.debug("Not running in Docker environment")
    return False


def is_running_in_docker() -> bool:
    """Whether this process runs inside a container.

    The public name for the detection both factories here use, for a border
    router adapter that builds its own radio control but must make the same
    Docker-vs-bare-metal choice. It calls through ``_is_running_in_docker`` so
    a test that patches that name patches this too.
    """
    return _is_running_in_docker()


def create_rcp_manager(
    force_container: Optional[bool] = None,
) -> Union[RCPManager, RCPManagerContainer]:
    """Factory function to create appropriate RCP manager.

    Auto-detects Docker environment unless explicitly overridden.

    Args:
        force_container: Optional override for RCP manager type:
            - None (default): Auto-detect environment (Docker = container, else = systemd)
            - True: Force container mode (uses Docker socket proxy)
            - False: Force systemd mode (uses systemctl/wsbrd)

    Returns:
        RCPManager (systemd) or RCPManagerContainer (Docker) instance

    Examples:
        # Auto-detect (recommended)
        manager = create_rcp_manager()

        # Force container mode (testing)
        manager = create_rcp_manager(force_container=True)

        # Force systemd mode (edge cases)
        manager = create_rcp_manager(force_container=False)
    """
    # Explicit override takes precedence, otherwise auto-detect
    use_container = force_container if force_container is not None else _is_running_in_docker()

    if use_container:
        log.info("Using containerized RCP manager (Docker socket proxy)")
        return RCPManagerContainer()
    log.info("Using systemd RCP manager")
    return RCPManager()


def create_rcp_log_source(
    force_container: Optional[bool] = None,
    since_unix_s: Optional[int] = None,
) -> RCPLogSourcePort:
    """Factory for the RCP-log-source adapter used by ``RCPHealthMonitor``.

    Mirrors ``create_rcp_manager()``: auto-detects the Docker environment
    via ``_is_running_in_docker()`` and returns the matching adapter.

    Args:
        force_container: Optional override for adapter selection:
            - ``None`` (default): auto-detect (Docker → container,
              otherwise → systemd stub).
            - ``True``: force container mode (Docker socket proxy).
            - ``False``: force systemd mode (raises ``NotImplementedError``
              on first iteration).
        since_unix_s: Forwarded to the container adapter so the streamed
            log endpoint replays only entries with ``epoch >= since``.
            ``None`` means "from now" (no historical replay). Ignored by
            the systemd stub.

    Returns:
        A ``DockerProxyRCPLogSource`` or ``SystemdJournalRCPLogSource``.
    """
    use_container = force_container if force_container is not None else _is_running_in_docker()

    if use_container:
        # Lazy import: keeps ``httpx`` out of the static import chain
        # reachable from ``src.core`` (see .importlinter core_purity).
        from src.infrastructure.rcp.docker_log_source import DockerProxyRCPLogSource

        log.info("Using DockerProxyRCPLogSource (since_unix_s=%s)", since_unix_s)
        return DockerProxyRCPLogSource(since_unix_s=since_unix_s)
    log.info("Using SystemdJournalRCPLogSource (NotImplemented stub)")
    return SystemdJournalRCPLogSource()
