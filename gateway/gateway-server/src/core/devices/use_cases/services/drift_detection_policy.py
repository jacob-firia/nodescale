# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""What a successful write means, per property.

Maps each write (identified by prop_name + PropAccess) to a DriftPolicy, which
answers one question for PropertySyncManager: when the device acknowledges this
write, is it done?

For a persistent setting the answer is no — an ACK says the request arrived, not
that the value was stored, so the write stays pending until the device reports
the value back. For a self-clearing one-shot the answer is yes, and waiting for
an echo would wait forever by design. For a property some other coordinator owns,
the question is not this module's to answer.

Sync completion is driven by the property's access mode, and mesh schema
types are core's own vocabulary.
"""

from __future__ import annotations

from enum import Enum

from src.core.devices.use_cases.commands.commands_domain import is_orchestration_owned
from src.mesh.feature_encoder import PropAccess


class DriftPolicy(Enum):
    AWAIT_ECHO = "await_echo"
    """RW_NV: the ACK settles nothing. Stay pending, ride every poll, and clear
    only when the device reports the value back. Once settled, a later report
    that disagrees is drift, and the value is sent again."""

    SETTLE_ON_ACK = "settle_on_ack"
    """RW fire-and-forget: mark SYNCED on the 2.05. Firmware applies the value
    and typically self-clears, so the reported value is *expected* to diverge —
    waiting for an echo would wait forever, and calling the divergence drift
    would re-send a command the device already carried out."""

    BYPASS = "bypass"
    """Not this manager's property. Orchestration-owned names are driven by an
    external coordinator, and read-only properties are not written at all."""


def policy_for(feature_set: str, prop_name: str, access: PropAccess) -> DriftPolicy:
    """Return the DriftPolicy for a given (feature_set, prop_name, access).

    Property name takes priority over access mode for ORCHESTRATION_OWNED
    properties — they bypass drift detection regardless of their declared
    access flags.

    Args:
        feature_set: The feature set the property belongs to (e.g. "node");
            orchestration ownership is per (feature set, property).
        prop_name: The bare property name (e.g. "rebootTmo"), not the
            fully-qualified "feature_set.property_name" form.
        access: The PropAccess bitmask from the feature registry.

    Returns:
        DriftPolicy enum value.
    """
    if is_orchestration_owned(feature_set, prop_name):
        return DriftPolicy.BYPASS
    if access == PropAccess.RW_NV:
        return DriftPolicy.AWAIT_ECHO
    if access == PropAccess.RW:
        return DriftPolicy.SETTLE_ON_ACK
    # Read-only and unknown access: bypass (no writes should happen anyway).
    return DriftPolicy.BYPASS
