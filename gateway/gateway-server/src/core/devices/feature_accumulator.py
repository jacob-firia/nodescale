# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Per-node feature accumulator — test-only fixture.

Its public methods support unit-test construction of FeatureSet
collections. The production read path runs through
``Node._feature_data`` via ``merge_feature_data``; this class is not
on the hot path."""

from __future__ import annotations

import logging
from typing import Any, Optional

from src.core.devices.feature_set import FeatureSet

log = logging.getLogger(__name__)


class FeatureAccumulator:
    """Per-node feature-set accumulator — test-only fixture.

    It is not the production read path for differential poll responses.
    Its methods exist only for unit-test construction of feature-set
    fixtures; the production code path is Node._feature_data via
    merge_feature_data.
    """

    __slots__ = ("feature_sets", "mac", "uri")

    def __init__(self, mac: str, uri: str) -> None:
        # mac and uri are kept here only for log strings; they are not
        # authoritative — the TransportNodeProxy owns the canonical copies.
        self.mac = mac
        self.uri = uri
        self.feature_sets: dict[str, FeatureSet] = {}

    def _ensure_feature_set(self, feature_name: str) -> FeatureSet:
        """Lazily create a FeatureSet for `feature_name` using `features_desc` defaults."""
        if feature_name not in self.feature_sets:
            try:
                from src.mesh.feature_data import create_feature_data

                initial = create_feature_data(feature_name)
                self.feature_sets[feature_name] = FeatureSet(feature_name, initial)
                log.debug("Created feature set '%s' for node %s", feature_name, self.mac)
            except (ImportError, KeyError):
                self.feature_sets[feature_name] = FeatureSet(feature_name)
                log.warning(
                    "Created generic feature set for unknown type '%s' on node %s",
                    feature_name,
                    self.mac,
                )
        return self.feature_sets[feature_name]

    def get_feature_set(self, feature_name: str) -> Optional[FeatureSet]:
        return self.feature_sets.get(feature_name)

    def get_reported_data(self) -> dict[str, Any]:
        """Full snapshot for sync verification. Each value is an independent dict copy."""
        return {name: fs.get_data() for name, fs in self.feature_sets.items()}
