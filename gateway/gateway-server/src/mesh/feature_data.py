# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Typed data access layer for mesh feature sets."""

import logging
from collections.abc import Iterator, Mapping
from enum import Enum
from typing import Any

from . import features_desc
from .feature_encoder import FeatureSet, PropType

log = logging.getLogger(__name__)


# -- Enums -----------------------------------------------------------------


class ConnectionStatus(Enum):
    """Connection status for a mesh node."""

    ONLINE = "online"
    OFFLINE = "offline"
    UNKNOWN = "unknown"


# -- Feature Data Factory ---------------------------------------------------


class _FeatureSets(Mapping[str, FeatureSet]):
    """Feature-set name -> definition, in position order, read on first use.

    The data model is built the first time anything reads it, so a product
    registers its packs' fragments before that. Binding this mapping at
    import reads nothing: importing the mesh package leaves the model open.
    """

    _sets: dict[str, FeatureSet] | None = None

    def _resolved(self) -> dict[str, FeatureSet]:
        if self._sets is None:
            self._sets = {fs.name: fs for fs in features_desc.FEATURE_SETS}
        return self._sets

    def __getitem__(self, name: str) -> FeatureSet:
        return self._resolved()[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._resolved())

    def __len__(self) -> int:
        return len(self._resolved())

    def __repr__(self) -> str:
        return f"FEATURES({list(self._resolved())!r})"


FEATURES: Mapping[str, FeatureSet] = _FeatureSets()


def create_feature_data(feature_name: str) -> dict[str, Any]:
    """Create default feature data dictionary from schema.

    Uses the schema definition in features_desc.py to generate a dictionary
    with all properties set to their type-appropriate default values.

    Args:
        feature_name: Name of the feature set (e.g., "envsns", "node", "pwr")

    Returns:
        Dictionary with property names as keys and default values

    Raises:
        KeyError: If feature_name is not a known feature set

    Example:
        >>> create_feature_data("envsns")
        {"air_temp": 0.0, "humidity": 0.0, "sensor_ok": False,
         "sample_interval": 0, "heater_en": False, ...}
    """
    if feature_name not in FEATURES:
        raise KeyError(f"Unknown feature set: {feature_name}")

    feature_schema = FEATURES[feature_name]
    # Legacy properties belong to older firmware; a mock models the current one.
    return {prop.name: _get_default_value(prop.prop_type) for prop in feature_schema.properties}


def _get_default_value(prop_type: PropType) -> Any:
    """Get default value for a property type.

    Args:
        prop_type: The property type enum value

    Returns:
        Type-appropriate default value:
        - BOOL: False
        - UINT8, UINT16, UINT32, INT32, UINT64, INT64: 0
        - FLOAT: 0.0
        - FLOAT_ARRAY: []
        - BYTE_STRING: b""
        - TEXT: ""
    """
    defaults = {
        PropType.BOOL: False,
        PropType.UINT8: 0,
        PropType.UINT16: 0,
        PropType.UINT32: 0,
        PropType.INT32: 0,
        PropType.UINT64: 0,
        PropType.INT64: 0,
        PropType.FLOAT: 0.0,
        PropType.FLOAT_ARRAY: [],
        PropType.BYTE_STRING: b"",
        PropType.TEXT: "",
    }
    return defaults.get(prop_type)


def is_known_feature(feature_name: str) -> bool:
    """Check if a feature name is defined in the schema.

    Args:
        feature_name: Name to check

    Returns:
        True if the feature is defined in features_desc.py
    """
    return feature_name in FEATURES
