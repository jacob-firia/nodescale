# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The site's fleet rollup, as ``GET /api/v1/site`` reports it.

**Why this module holds only one function.** A rollup that carries one pack's
mode distribution and summaries belongs to that pack, beside the types it
returns: a product without the pack has no devices to fill them. Core's own
rollup is ``CoreFleetRollup``, built directly by the site builders. Keep it
that way: core reaching into a pack for those types is forbidden by the import
contracts, and it fails at boot with an ImportError before lint ever gets a
chance to say so.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.core.devices.rules.node_view_model_base import NodeViewModelBase


def count_expected_down(node_vms: Iterable[NodeViewModelBase]) -> int:
    """Devices inside a gateway-initiated reboot or OTA window.

    Counted over the full fleet, parked rows included: an expected-down window
    is a fact about a device the gateway rebooted, and it opens and closes the
    same way whether or not the site is relying on that device.
    """
    return sum(1 for w in node_vms if w.expected_down_state is not None)
