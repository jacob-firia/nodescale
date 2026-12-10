# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tell the rest of the gateway that the site location changed.

The site location is stored by the gateway context, but other contexts act on
it — data fetched for it, and a pack may act on what is fetched. Each
follows a saved change at once, not at the next restart.

``GatewaySettingsService`` is built per request, so it cannot hold listeners
itself. The composition root builds one ``SiteLocationListeners`` per app,
subscribes whatever must follow the location, and the request-scoped service
notifies it after every save that changes the stored coordinates. The gateway
context never learns who is listening, which keeps it free of imports from the
contexts that react.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from collections.abc import Callable

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class SiteLocationChange:
    """A committed change to the stored site location.

    ``old_lat``/``old_lng`` are the stored values before the save, ``None``
    when no location had been stored.
    """

    old_lat: Optional[float]
    old_lng: Optional[float]
    lat: float
    lng: float


class SiteLocationListeners:
    """The listeners one app has subscribed to site-location changes.

    A listener runs synchronously, inside the request that saved the location,
    after the save has committed. It must therefore return quickly: anything
    slow (a provider lookup over the network) belongs in a task it starts.
    """

    def __init__(self) -> None:
        self._listeners: list[Callable[[SiteLocationChange], None]] = []

    def subscribe(self, listener: Callable[[SiteLocationChange], None]) -> Callable[[], None]:
        """Add ``listener``; call the returned function to remove it again."""
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def notify(self, change: SiteLocationChange) -> None:
        """Hand ``change`` to every listener.

        The location is already saved when this runs, so a listener that
        raises must not turn the save into an error response, nor stop the
        listeners after it. Each failure is logged with its traceback.
        """
        for listener in list(self._listeners):
            try:
                listener(change)
            except Exception:
                log.exception(
                    "A site-location listener failed; the location was saved but %r did not follow it", listener
                )
