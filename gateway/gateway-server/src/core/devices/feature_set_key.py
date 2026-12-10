# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Feature set composite key."""

from __future__ import annotations

from typing import NamedTuple


class FeatureSetKey(NamedTuple):
    """Composite key: (device_id, feature_name)."""

    device_id: str
    feature_name: str
