# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How fast a campaign may send on each mesh technology, and in what fragment size. Pure.

The defaults and caps, and why they are what they are, are in
``core.firmware.rules.multicast_pacing``: the gateway's firmware settings start
from them. A campaign sends at the pacing the settings give its mesh
(``MfotaCampaignService``'s ``pacing``), within the caps.
"""

from __future__ import annotations

from dataclasses import replace

from src.core.firmware.rules.multicast_pacing import (
    MAX_RATE_PPS as MAX_RATE_PPS,
)
from src.core.firmware.rules.multicast_pacing import (
    THREAD_PACING as THREAD_PACING,
)
from src.core.firmware.rules.multicast_pacing import (
    WISUN_PACING as WISUN_PACING,
)
from src.core.firmware.rules.multicast_pacing import (
    MeshPacing as MeshPacing,
)
from src.core.firmware.rules.multicast_pacing import (
    pacing_for as pacing_for,
)
from src.core.mfota.rules.fragments import min_frag_size


def with_settings(technology: str, rate_pps: float, frag_size: int) -> MeshPacing:
    """A technology's pacing with the operator's rate and fragment in place of the defaults; its cap stays."""
    return replace(pacing_for(technology), default_rate_pps=rate_pps, frag_size=frag_size)


def frag_size_for(technology: str, image_size: int, pacing: MeshPacing | None = None) -> int:
    """The fragment a campaign of this image sends.

    The mesh's (``pacing``, else the default), or larger if the image needs it.
    """
    return max((pacing or pacing_for(technology)).frag_size, min_frag_size(image_size))
