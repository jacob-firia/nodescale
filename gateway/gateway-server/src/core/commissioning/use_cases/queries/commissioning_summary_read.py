# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a pack's commissioning summary contribution is given on each read.

Kept apart from the summary query, which reaches the commissioning service and
its persistence, so the pack contract can name it without importing either.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from src.core.devices.ports import StorePort


@dataclass(frozen=True)
class CommissioningSummaryRead:
    """What each of the packs' commissioning summary contributions is given on a read.

    Attributes:
        device_type: The device kind the read is scoped to, or ``None`` for every kind.
        store: The node store, for the names and state of the devices a
            contribution lists.
    """

    device_type: Optional[str]
    store: StorePort
