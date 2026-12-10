# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tell the packs that a device finished commissioning.

Each pack hook (``PackServices.on_device_commissioned``) is called with the
device's node id and when it was commissioned, once the device is in
service. A hook is the pack's own follow-up work, so one that fails is logged
and the rest still run: the device is commissioned either way.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from datetime import datetime

log = logging.getLogger(__name__)


def run_commissioned_hooks(
    hooks: Iterable[Callable[[str, datetime], None]], node_id: str, commissioned_at: datetime
) -> None:
    """Call each hook with the node id and the commissioning time, logging any that raises."""
    for hook in hooks:
        try:
            hook(node_id, commissioned_at)
        except Exception:
            log.exception(
                "commissioned hook %s failed for node %s",
                getattr(hook, "__qualname__", repr(hook)),
                node_id,
            )
