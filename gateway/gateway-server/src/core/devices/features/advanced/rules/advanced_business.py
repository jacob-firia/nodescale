# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure business logic for Advanced Property Editor.

This module contains pure validation functions with no external dependencies.
All functions are testable without mocks.
"""

from dataclasses import dataclass
from typing import Any, Optional

from src.mesh.feature_encoder import PropAccess, PropType


@dataclass
class ValidationResult:
    """Result of a validation operation."""

    valid: bool
    error_message: Optional[str] = None


# The data model's access flags and property types, by the names these rules use.
PROP_ACCESS_READ = PropAccess.READ
PROP_ACCESS_WRITE = PropAccess.WRITE
PROP_ACCESS_RW = PropAccess.RW
PROP_ACCESS_NV = PropAccess.NV
PROP_ACCESS_RW_NV = PropAccess.RW_NV
PROP_ACCESS_VOLATILE = PropAccess.VOLATILE

PROP_TYPE_BOOL = PropType.BOOL
PROP_TYPE_UINT8 = PropType.UINT8
PROP_TYPE_UINT16 = PropType.UINT16
PROP_TYPE_UINT32 = PropType.UINT32
PROP_TYPE_INT32 = PropType.INT32
PROP_TYPE_UINT64 = PropType.UINT64
PROP_TYPE_INT64 = PropType.INT64
PROP_TYPE_FLOAT = PropType.FLOAT
PROP_TYPE_FLOAT_ARRAY = PropType.FLOAT_ARRAY
PROP_TYPE_UINT8_ARRAY = PropType.UINT8_ARRAY
PROP_TYPE_UINT64_ARRAY = PropType.UINT64_ARRAY
PROP_TYPE_BYTE_STRING = PropType.BYTE_STRING
PROP_TYPE_TEXT = PropType.TEXT


def validate_feature_set_exists(feature_name: str, available_features: dict[str, Any]) -> ValidationResult:
    """Validate that a feature set exists in the available features.

    Args:
        feature_name: Name of the feature set to validate
        available_features: Dictionary of available feature sets (name -> FeatureSet)

    Returns:
        ValidationResult with valid=True if feature exists, otherwise valid=False with error message
    """
    if feature_name in available_features:
        return ValidationResult(valid=True)
    return ValidationResult(
        valid=False,
        error_message=f"Unknown feature set: '{feature_name}'",
    )


def validate_property_exists(
    property_name: str, feature_properties: dict[str, Any], feature_name: str
) -> ValidationResult:
    """Validate that a property exists within a feature set.

    Args:
        property_name: Name of the property to validate
        feature_properties: Dictionary of properties in the feature set (name -> PropDescriptor)
        feature_name: Name of the feature set (for error message)

    Returns:
        ValidationResult with valid=True if property exists, otherwise valid=False with error message
    """
    if property_name in feature_properties:
        return ValidationResult(valid=True)
    return ValidationResult(
        valid=False,
        error_message=f"Unknown property '{property_name}' in feature set '{feature_name}'",
    )


def validate_property_writable(access_flags: int, property_name: str, feature_name: str) -> ValidationResult:
    """Validate that a property is writable based on its access flags.

    Args:
        access_flags: Access flags from PropDescriptor.access (PropAccess enum value)
        property_name: Name of the property (for error message)
        feature_name: Name of the feature set (for error message)

    Returns:
        ValidationResult with valid=True if property is writable, otherwise valid=False with error message
    """
    if access_flags & PROP_ACCESS_WRITE:
        return ValidationResult(valid=True)
    return ValidationResult(
        valid=False,
        error_message=f"Property '{property_name}' in feature set '{feature_name}' is read-only",
    )


def validate_property_value_type(  # noqa: C901
    value: Any,
    prop_type: int,
    property_name: str,
    *,
    text_capacity: int | None = None,
) -> ValidationResult:
    """Validate that a value matches the expected property type.

    Args:
        value: The value to validate
        prop_type: Property type from PropDescriptor.prop_type (PropType enum value)
        property_name: Name of the property (for error message)
        text_capacity: For a TEXT property, its buffer size on the node with the
            NUL included; the longest value is one byte less of UTF-8. None
            skips the length check.

    Returns:
        ValidationResult with valid=True if type matches, otherwise valid=False with error message
    """
    if prop_type == PROP_TYPE_BOOL:
        if isinstance(value, bool):
            return ValidationResult(valid=True)
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects bool, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_UINT8:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 255:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects uint8 (0-255), got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects uint8, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_UINT16:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 65535:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects uint16 (0-65535), got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects uint16, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_UINT32:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 4294967295:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects uint32 (0-4294967295), got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects uint32, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_INT32:
        if isinstance(value, int) and not isinstance(value, bool):
            if -2147483648 <= value <= 2147483647:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects int32, got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects int32, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_UINT64:
        if isinstance(value, int) and not isinstance(value, bool):
            if 0 <= value <= 18446744073709551615:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects uint64, got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects uint64, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_INT64:
        if isinstance(value, int) and not isinstance(value, bool):
            if -9223372036854775808 <= value <= 9223372036854775807:
                return ValidationResult(valid=True)
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects int64, got {value}",
            )
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects int64, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_FLOAT:
        # Input validation: accept int for float (lenient).
        # Coercion to float happens in src.mesh.codec.coerce_domain_properties()
        # at the HTTP ingress boundary.
        if isinstance(value, int | float) and not isinstance(value, bool):
            return ValidationResult(valid=True)
        return ValidationResult(
            valid=False,
            error_message=f"Property '{property_name}' expects float, got {type(value).__name__}",
        )

    if prop_type == PROP_TYPE_FLOAT_ARRAY:
        if not isinstance(value, list):
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects float array, got {type(value).__name__}",
            )
        for i, item in enumerate(value):
            if not isinstance(item, int | float) or isinstance(item, bool):
                return ValidationResult(
                    valid=False,
                    error_message=f"Property '{property_name}' float array element {i} is not a number",
                )
        return ValidationResult(valid=True)

    if prop_type == PROP_TYPE_TEXT:
        if not isinstance(value, str):
            return ValidationResult(
                valid=False,
                error_message=f"Property '{property_name}' expects text, got {type(value).__name__}",
            )
        if text_capacity is not None and text_capacity > 0:
            size = len(value.encode("utf-8"))
            if size > text_capacity - 1:
                return ValidationResult(
                    valid=False,
                    error_message=(
                        f"Property '{property_name}' holds at most {text_capacity - 1} bytes of text, "
                        f"got {size}"
                    ),
                )
        return ValidationResult(valid=True)

    return ValidationResult(
        valid=False,
        error_message=f"Unknown property type {prop_type} for property '{property_name}'",
    )


def convert_access_to_enum(access_flags: int) -> str:
    """Convert access flags integer to human-readable enum string.

    Args:
        access_flags: Access flags from PropDescriptor.access

    Returns:
        String representation: "read", "write", "read_write", "read_write_nv",
        "read_nv", "write_nv", "read_vol", or "unknown"
    """
    # VOLATILE composes with READ only (transient data isn't persistent).
    if (access_flags & PROP_ACCESS_VOLATILE) and (access_flags & PROP_ACCESS_READ):
        return "read_vol"
    # Check for RW_NV first (0x07 = RW | NV)
    if access_flags == PROP_ACCESS_RW_NV:
        return "read_write_nv"
    # Check for RW with NV
    if (access_flags & PROP_ACCESS_RW) == PROP_ACCESS_RW and (access_flags & PROP_ACCESS_NV):
        return "read_write_nv"
    # Check for RW without NV
    if (access_flags & PROP_ACCESS_RW) == PROP_ACCESS_RW:
        return "read_write"
    # Check for read with NV
    if (access_flags & PROP_ACCESS_READ) and (access_flags & PROP_ACCESS_NV):
        return "read_nv"
    # Check for write with NV
    if (access_flags & PROP_ACCESS_WRITE) and (access_flags & PROP_ACCESS_NV):
        return "write_nv"
    # Check for read only
    if access_flags & PROP_ACCESS_READ:
        return "read"
    # Check for write only
    if access_flags & PROP_ACCESS_WRITE:
        return "write"
    return "unknown"


def convert_prop_type_to_enum(prop_type: int) -> str:
    """Convert property type integer to human-readable enum string.

    Args:
        prop_type: Property type from PropDescriptor.prop_type

    Returns:
        String representation: "bool", "uint8", "uint16", "uint32", "int32",
                             "uint64", "int64", "float", "float_array",
                             "uint8_array", "uint64_array", "byte_string", or "text"
    """
    try:
        return PropType(prop_type).name.lower()
    except ValueError:
        return "unknown"


def get_available_feature_sets_for_node(node_feature_sets: dict[str, Any], all_features: dict[str, Any]) -> list[str]:
    """Get list of feature set names available on a node.

    Args:
        node_feature_sets: Feature sets present on the node
        all_features: All defined feature sets from features_desc

    Returns:
        List of feature set names that exist on the node
    """
    return [name for name in node_feature_sets if name in all_features]
