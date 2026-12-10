# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""RCP log-source adapters: the bare-metal stub, and the port they satisfy.

``RCPHealthMonitor`` reads wsbrd's stdout/stderr log stream to detect RCP
FATAL events. The transport differs by deployment mode:

* **Containerized gateway (the only deployment target).** wsbrd runs
  as a sibling container; gateway-server reaches it via the tecnativa
  docker-socket-proxy at ``http://localhost:2375``. See
  ``DockerProxyRCPLogSource`` in ``docker_log_source.py``.

* **Bare-metal / systemd.** wsbrd would run as a systemd unit; the log
  source would tail the journal. This path is dormant — no install
  scripts in ``deploy/`` set this up — so the systemd
  adapter is a placeholder that raises ``NotImplementedError`` to keep
  the contract explicit.

The port yields ``(stream_type, text_line, timestamp)`` tuples so the
monitor never has to deal with HTTP, multiplexed-frame headers, or
RFC3339Nano parsing — those concerns stay inside the adapter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

# The port and its line type are core's (``src/core/gateway/ports.py``), beside
# ``RCPManagerPort``; re-exported here for the adapters in this package.
from src.core.gateway.ports import LogLine, RCPLogSourcePort

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

__all__ = ["LogLine", "RCPLogSourcePort", "SystemdJournalRCPLogSource"]


class _UnsupportedLogSource:
    """Async iterator whose ``__anext__`` always raises ``NotImplementedError``.

    Used by ``SystemdJournalRCPLogSource.stream_lines()`` to signal that
    the bare-metal log path isn't implemented without resorting to an
    ``async def`` + unreachable ``yield`` pattern.
    """

    def __aiter__(self) -> _UnsupportedLogSource:
        return self

    async def __anext__(self) -> LogLine:
        raise NotImplementedError(
            "Bare-metal systemd log tailing is not implemented; "
            "gateway-server deploy target is Docker-only. See "
            "src/infrastructure/rcp/factory.py and "
            "deploy/compose.yml."
        )


class SystemdJournalRCPLogSource:
    """Placeholder for the bare-metal/systemd log-source path.

    No real implementation: gateway-server is exclusively deployed
    inside a container alongside a sibling wsbrd container (see
    ``deploy/compose.yml``). A systemd journal-tailing adapter
    would shell to ``journalctl -u wsbrd -f -o cat --no-pager`` (or use
    the ``systemd-python`` ``journal.Reader`` API) when that deployment
    mode is needed.

    Constructed for symmetry with ``RCPManager`` (the systemd RCP
    manager) so the factory in ``factory.py`` always returns a concrete
    type — the ``NotImplementedError`` only fires if a caller tries to
    iterate.
    """

    def stream_lines(self) -> AsyncIterator[LogLine]:
        return _UnsupportedLogSource()
