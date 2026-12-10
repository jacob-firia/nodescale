# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Status rows a pack adds to the gateway's network status.

The core reports one link of its own in ``GET /api/v1/gateway/status``'s
``networkStatus``: the mesh. A product that runs other services beside the
gateway (a link to a hosted service, a VPN) gives a row for each here
(``PackRegistration.status_rows``): the key it has in ``networkStatus``, a
probe that reports the service's state, and, when the row also belongs in the
component health report, the name of its health row and how a state maps to a
health state. The core runs every probe in a worker thread with its own
probes, keeps what each last reported, and names nothing about the service.
The pack declares the key on the model it gives the ``gateway_status``
response-model slot, so the OpenAPI document names it for its product only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

#: The network-status keys the core fills itself; a pack's row takes another name.
CORE_STATUS_ROW_KEYS: frozenset[str] = frozenset({"mesh"})


@dataclass(frozen=True)
class StatusRow:
    """One row a pack adds to the gateway's network status.

    ``probe`` blocks (an HTTP read, a command) and never raises: it returns a
    ``ServiceStatus`` value (``online``, ``offline``, ``active``, ``inactive``,
    ``starting`` or ``unavailable``). The core calls it in a worker thread
    every probe interval; until it first answers the row reads
    ``unavailable``. ``health`` maps the last state to a component health
    state and reason (``src.core.shared.health``), reported under
    ``health_component``; a row without one is in the network status only.
    """

    key: str
    probe: Callable[[], str]
    health_component: str | None = None
    health: Callable[[str], tuple[str, str | None]] | None = None

    def __post_init__(self) -> None:
        if (self.health_component is None) != (self.health is None):
            msg = f"status row {self.key!r}: give health_component and health together, or neither"
            raise ValueError(msg)
