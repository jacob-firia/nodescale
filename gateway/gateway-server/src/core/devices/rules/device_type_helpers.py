# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Device-kind derivation — single source of truth.

Every read site that asks "which kind of device is this?" routes through
``derive_device_type``. Each registered kind (``DeviceKind``) is identified by
its role's discriminator feature sets, and a device reporting the sets of
several kinds classifies as the kind with the lowest priority; a device
reporting none has no kind (None, "unknown" at the boundaries that need a
string).

The priority matters when a single device reports more than one kind's
discriminator sets (mock-net scenarios, firmware misconfigurations,
transitional firmware images); a pack sets its kinds' priorities for its own
hardware.

The per-kind discriminator feature sets are not hardcoded here — they are read
from the ROLES-backed device-kind registry in ``device_classification.py``
(``classification_kind_discriminators``), whose sole backing is the data
model's ROLES.

Source of feature-set names: the in-memory ``Node._feature_set_names`` set,
populated synchronously on each successful CoAP poll.  Devices that have never
polled return ``None`` here and are intentionally invisible on role-filtered
surfaces.  That is deliberate: a device with no feature data has reported no
evidence of what it is, and guessing from a stale config is how a role becomes
wrong and stays wrong.  An unpolled device is listed, just not under a role.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.devices.rules.device_classification import classification_kind_discriminators

if TYPE_CHECKING:
    from collections.abc import Iterable


def derive_device_type(feature_names: Iterable[str]) -> str | None:
    """Hierarchical positive ID from a set of feature-set names.

    Args:
        feature_names: any iterable of feature-set names — typically
            ``node.feature_set_names`` (a sorted list returned by the property)
            or ``feature_sets.keys()`` for the dict-form callers.

    Returns:
        The registered kind's name per the priority above, or ``None`` when no
        kind's discriminator feature set is present.  Callers that need a string default ("unknown") should use
        ``derive_device_type(...) or "unknown"`` at their boundary.

    Discriminators come from the ROLES-backed device-kind registry
    (``classification_kind_discriminators``), not a local frozenset — so the
    data model's ROLES is the single backing (a set several roles share is
    never a discriminator).
    """
    names = set(feature_names)
    for kind, discriminators in classification_kind_discriminators():
        if names & discriminators:
            return kind
    return None
