# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Wi-SUN network card query.

Reads the four facts the card is built from -- wsbrd.conf, wsbrd's br-info,
wsbrd's running values over D-Bus and the wsbrd container's state -- fresh on
every call, and hands them to the pure rule. Nothing is cached: a hand edit
to the file has to show on the next page load.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from src.core.gateway.rules.build_wisun_network_view import build_wisun_network_view

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from src.core.gateway.ports import RunningWisunValues, WsbrdFilesPort, WsbrdRadioPort
    from src.core.gateway.use_cases.schemas.gateway_schemas import (
        WisunActionId,
        WisunNetworkView,
        WisunOperationView,
    )


@dataclass(frozen=True)
class WisunNetworkSources:
    """Where the card's facts come from, wired once by the composition root.

    Attributes:
        files: wsbrd.conf and br-info.
        radio: The wsbrd container.
        read_running: wsbrd's running name and size; resolves to None when
            wsbrd does not answer on D-Bus.
    """

    files: WsbrdFilesPort
    radio: WsbrdRadioPort
    read_running: Callable[[], Awaitable[Optional[RunningWisunValues]]]


async def get_wisun_network(
    sources: WisunNetworkSources,
    *,
    can_edit: bool,
    offered_actions: frozenset[WisunActionId],
    operation: Optional[WisunOperationView] = None,
    rename_active: bool = False,
    can_rename: bool = False,
) -> WisunNetworkView:
    """Build the Wi-SUN card from freshly read facts.

    The two files are read off the event loop (an SD card can stall), while
    the container and D-Bus reads run side by side, each bounded by its own
    adapter's timeout.

    ``operation`` is the running or last-finished size change, start or
    restart. While one runs the notice offers no buttons: the radio is
    mid-restart, so the facts describe a moment of it, and any button would
    be refused as busy. The same holds while a network rename runs: it holds
    the radio from its first send until it is switched or cancelled.
    """
    if (operation is not None and operation.result is None) or rename_active:
        offered_actions = frozenset()
    config_read, br_info_text = await asyncio.to_thread(
        lambda: (sources.files.read_config(), sources.files.read_br_info())
    )
    inspection, running = await asyncio.gather(sources.radio.inspect(), sources.read_running())
    view = build_wisun_network_view(
        config_read=config_read,
        br_info_text=br_info_text,
        running=running,
        inspection=inspection,
        can_edit=can_edit,
        offered_actions=offered_actions,
        can_rename=can_rename,
    )
    view.operation = operation
    return view
