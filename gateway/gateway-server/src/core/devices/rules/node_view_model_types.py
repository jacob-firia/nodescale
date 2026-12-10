# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The device view-model variant the core defines: the generic fallback.

Every variant is a `NodeViewModelBase` whose `kind` discriminates it. A pack
defines its own device kinds' variants and contributes them through
`PackRegistration.view_model_variants`; the device view-model routes union them
with the generic variant here.

`NodeViewModelBase` and its support types (`ChargePhase`, `FirmwareStatus`,
`ExpectedDownChipData`, `DriftAlarmEntry`) live in the leaf module
`node_view_model_base` so a pack's view models can compose the base
without forming an import cycle.
"""

from __future__ import annotations

from typing import Literal

from src.core.devices.rules.node_view_model_base import NodeViewModelBase


class GenericNodeViewModel(NodeViewModelBase):
    """Fallback for nodes whose feature-set membership doesn't classify into a known role."""

    kind: Literal["unknown"] = "unknown"
