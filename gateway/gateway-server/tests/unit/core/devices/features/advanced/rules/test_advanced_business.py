# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for Advanced Property Editor business logic.

These tests are pure unit tests with no external dependencies or mocks required.
"""

from src.core.devices.features.advanced.rules.advanced_business import (
    PROP_ACCESS_NV,
    PROP_ACCESS_READ,
    PROP_ACCESS_RW,
    PROP_ACCESS_RW_NV,
    PROP_ACCESS_WRITE,
    PROP_TYPE_BOOL,
    PROP_TYPE_FLOAT,
    PROP_TYPE_FLOAT_ARRAY,
    PROP_TYPE_INT32,
    PROP_TYPE_INT64,
    PROP_TYPE_UINT8,
    PROP_TYPE_UINT8_ARRAY,
    PROP_TYPE_UINT16,
    PROP_TYPE_UINT32,
    PROP_TYPE_UINT64,
    PROP_TYPE_UINT64_ARRAY,
    convert_access_to_enum,
    convert_prop_type_to_enum,
    get_available_feature_sets_for_node,
    validate_feature_set_exists,
    validate_property_exists,
    validate_property_value_type,
    validate_property_writable,
)
from src.mesh.features_desc import NODE_SET


class TestValidateFeatureSetExists:
    """Tests for validate_feature_set_exists function."""

    def test_returns_valid_for_known_feature(self) -> None:
        """Should return valid=True for a known feature set."""
        available: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}, "tagctl": {}}
        result = validate_feature_set_exists(NODE_SET, available)
        assert result.valid is True
        assert result.error_message is None

    def test_returns_invalid_for_unknown_feature(self) -> None:
        """Should return valid=False with error message for unknown feature set."""
        available: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}}
        result = validate_feature_set_exists("unknown", available)
        assert result.valid is False
        assert result.error_message is not None
        assert "Unknown feature set" in result.error_message
        assert "unknown" in result.error_message

    def test_returns_invalid_for_empty_features(self) -> None:
        """Should return valid=False when no features available."""
        result = validate_feature_set_exists(NODE_SET, {})
        assert result.valid is False

    def test_case_sensitive_matching(self) -> None:
        """Feature names should be case-sensitive."""
        available: dict[str, dict[str, object]] = {NODE_SET: {}}
        result = validate_feature_set_exists("Node", available)
        assert result.valid is False


class TestValidatePropertyExists:
    """Tests for validate_property_exists function."""

    def test_returns_valid_for_known_property(self) -> None:
        """Should return valid=True for a known property."""
        properties: dict[str, dict[str, object]] = {"ledA1": {}, "uptime": {}, "meshRssi": {}}
        result = validate_property_exists("ledA1", properties, NODE_SET)
        assert result.valid is True
        assert result.error_message is None

    def test_returns_invalid_for_unknown_property(self) -> None:
        """Should return valid=False with error message for unknown property."""
        properties: dict[str, dict[str, object]] = {"ledA1": {}, "uptime": {}}
        result = validate_property_exists("unknown", properties, NODE_SET)
        assert result.valid is False
        assert result.error_message is not None
        assert "Unknown property" in result.error_message
        assert "unknown" in result.error_message
        assert NODE_SET in result.error_message

    def test_returns_invalid_for_empty_properties(self) -> None:
        """Should return valid=False when no properties exist."""
        result = validate_property_exists("ledA1", {}, NODE_SET)
        assert result.valid is False


class TestValidatePropertyWritable:
    """Tests for validate_property_writable function."""

    def test_returns_valid_for_write_access(self) -> None:
        """Should return valid=True for WRITE access."""
        result = validate_property_writable(PROP_ACCESS_WRITE, "ledA1", NODE_SET)
        assert result.valid is True
        assert result.error_message is None

    def test_returns_valid_for_rw_access(self) -> None:
        """Should return valid=True for RW access."""
        result = validate_property_writable(PROP_ACCESS_RW, "ledA1", NODE_SET)
        assert result.valid is True

    def test_returns_valid_for_rw_nv_access(self) -> None:
        """Should return valid=True for RW_NV access."""
        result = validate_property_writable(PROP_ACCESS_RW_NV, "fwMainSet", NODE_SET)
        assert result.valid is True

    def test_returns_invalid_for_read_only(self) -> None:
        """Should return valid=False with error message for READ only access."""
        result = validate_property_writable(PROP_ACCESS_READ, "uptime", NODE_SET)
        assert result.valid is False
        assert result.error_message is not None
        assert "read-only" in result.error_message
        assert "uptime" in result.error_message
        assert NODE_SET in result.error_message

    def test_returns_invalid_for_read_nv(self) -> None:
        """Should return valid=False for READ | NV (no write bit)."""
        result = validate_property_writable(PROP_ACCESS_READ | PROP_ACCESS_NV, "prop", "fs")
        assert result.valid is False


class TestValidatePropertyValueType:
    """Tests for validate_property_value_type function."""

    # Boolean tests
    def test_bool_accepts_true(self) -> None:
        """Should accept True for bool type."""
        result = validate_property_value_type(True, PROP_TYPE_BOOL, "ledA1")
        assert result.valid is True

    def test_bool_accepts_false(self) -> None:
        """Should accept False for bool type."""
        result = validate_property_value_type(False, PROP_TYPE_BOOL, "ledA1")
        assert result.valid is True

    def test_bool_rejects_int(self) -> None:
        """Should reject integer for bool type."""
        result = validate_property_value_type(1, PROP_TYPE_BOOL, "ledA1")
        assert result.valid is False
        assert result.error_message is not None
        assert "expects bool" in result.error_message

    def test_bool_rejects_string(self) -> None:
        """Should reject string for bool type."""
        result = validate_property_value_type("true", PROP_TYPE_BOOL, "ledA1")
        assert result.valid is False

    # uint8 tests
    def test_uint8_accepts_zero(self) -> None:
        """Should accept 0 for uint8 type."""
        result = validate_property_value_type(0, PROP_TYPE_UINT8, "prop")
        assert result.valid is True

    def test_uint8_accepts_max(self) -> None:
        """Should accept 255 for uint8 type."""
        result = validate_property_value_type(255, PROP_TYPE_UINT8, "prop")
        assert result.valid is True

    def test_uint8_rejects_negative(self) -> None:
        """Should reject negative values for uint8 type."""
        result = validate_property_value_type(-1, PROP_TYPE_UINT8, "prop")
        assert result.valid is False
        assert result.error_message is not None
        assert "0-255" in result.error_message

    def test_uint8_rejects_overflow(self) -> None:
        """Should reject values > 255 for uint8 type."""
        result = validate_property_value_type(256, PROP_TYPE_UINT8, "prop")
        assert result.valid is False

    def test_uint8_rejects_float(self) -> None:
        """Should reject float for uint8 type."""
        result = validate_property_value_type(1.5, PROP_TYPE_UINT8, "prop")
        assert result.valid is False

    def test_uint8_rejects_bool(self) -> None:
        """Should reject bool for uint8 type (bool is subclass of int)."""
        result = validate_property_value_type(True, PROP_TYPE_UINT8, "prop")
        assert result.valid is False

    # uint16 tests
    def test_uint16_accepts_max(self) -> None:
        """Should accept 65535 for uint16 type."""
        result = validate_property_value_type(65535, PROP_TYPE_UINT16, "prop")
        assert result.valid is True

    def test_uint16_rejects_overflow(self) -> None:
        """Should reject values > 65535 for uint16 type."""
        result = validate_property_value_type(65536, PROP_TYPE_UINT16, "prop")
        assert result.valid is False

    # uint32 tests
    def test_uint32_accepts_max(self) -> None:
        """Should accept 4294967295 for uint32 type."""
        result = validate_property_value_type(4294967295, PROP_TYPE_UINT32, "prop")
        assert result.valid is True

    def test_uint32_rejects_overflow(self) -> None:
        """Should reject values > 4294967295 for uint32 type."""
        result = validate_property_value_type(4294967296, PROP_TYPE_UINT32, "prop")
        assert result.valid is False

    # int32 tests
    def test_int32_accepts_negative(self) -> None:
        """Should accept negative values for int32 type."""
        result = validate_property_value_type(-2147483648, PROP_TYPE_INT32, "prop")
        assert result.valid is True

    def test_int32_accepts_positive(self) -> None:
        """Should accept positive values for int32 type."""
        result = validate_property_value_type(2147483647, PROP_TYPE_INT32, "prop")
        assert result.valid is True

    def test_int32_rejects_overflow(self) -> None:
        """Should reject values outside int32 range."""
        result = validate_property_value_type(2147483648, PROP_TYPE_INT32, "prop")
        assert result.valid is False

    # uint64 tests
    def test_uint64_accepts_large_value(self) -> None:
        """Should accept large values for uint64 type."""
        result = validate_property_value_type(18446744073709551615, PROP_TYPE_UINT64, "prop")
        assert result.valid is True

    def test_uint64_rejects_negative(self) -> None:
        """Should reject negative values for uint64 type."""
        result = validate_property_value_type(-1, PROP_TYPE_UINT64, "prop")
        assert result.valid is False

    # int64 tests
    def test_int64_accepts_negative(self) -> None:
        """Should accept negative values for int64 type."""
        result = validate_property_value_type(-9223372036854775808, PROP_TYPE_INT64, "prop")
        assert result.valid is True

    # float tests
    def test_float_accepts_float(self) -> None:
        """Should accept float for float type."""
        result = validate_property_value_type(3.14159, PROP_TYPE_FLOAT, "prop")
        assert result.valid is True

    def test_float_accepts_int(self) -> None:
        """Should accept integer as float (implicit conversion)."""
        result = validate_property_value_type(42, PROP_TYPE_FLOAT, "prop")
        assert result.valid is True

    def test_float_accepts_negative(self) -> None:
        """Should accept negative float."""
        result = validate_property_value_type(-273.15, PROP_TYPE_FLOAT, "prop")
        assert result.valid is True

    def test_float_rejects_string(self) -> None:
        """Should reject string for float type."""
        result = validate_property_value_type("3.14", PROP_TYPE_FLOAT, "prop")
        assert result.valid is False

    def test_float_rejects_bool(self) -> None:
        """Should reject bool for float type."""
        result = validate_property_value_type(True, PROP_TYPE_FLOAT, "prop")
        assert result.valid is False

    # float_array tests
    def test_float_array_accepts_list_of_floats(self) -> None:
        """Should accept list of floats for float_array type."""
        result = validate_property_value_type([1.0, 2.0, 3.0], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is True

    def test_float_array_accepts_list_of_ints(self) -> None:
        """Should accept list of integers (implicit conversion)."""
        result = validate_property_value_type([1, 2, 3], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is True

    def test_float_array_accepts_empty_list(self) -> None:
        """Should accept empty list for float_array type."""
        result = validate_property_value_type([], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is True

    def test_float_array_accepts_mixed_numeric(self) -> None:
        """Should accept mixed int/float list."""
        result = validate_property_value_type([1, 2.5, 3], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is True

    def test_float_array_rejects_non_list(self) -> None:
        """Should reject non-list for float_array type."""
        result = validate_property_value_type(1.0, PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is False
        assert result.error_message is not None
        assert "expects float array" in result.error_message

    def test_float_array_rejects_list_with_string(self) -> None:
        """Should reject list containing non-numeric values."""
        result = validate_property_value_type([1.0, "two", 3.0], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is False
        assert result.error_message is not None
        assert "element" in result.error_message

    def test_float_array_rejects_list_with_bool(self) -> None:
        """Should reject list containing bool values."""
        result = validate_property_value_type([1.0, True, 3.0], PROP_TYPE_FLOAT_ARRAY, "prop")
        assert result.valid is False


class TestConvertAccessToEnum:
    """Tests for convert_access_to_enum function."""

    def test_read_only(self) -> None:
        """Should convert READ to 'read'."""
        assert convert_access_to_enum(PROP_ACCESS_READ) == "read"

    def test_write_only(self) -> None:
        """Should convert WRITE to 'write'."""
        assert convert_access_to_enum(PROP_ACCESS_WRITE) == "write"

    def test_read_write(self) -> None:
        """Should convert RW to 'read_write'."""
        assert convert_access_to_enum(PROP_ACCESS_RW) == "read_write"

    def test_read_write_nv(self) -> None:
        """Should convert RW_NV to 'read_write_nv'."""
        assert convert_access_to_enum(PROP_ACCESS_RW_NV) == "read_write_nv"

    def test_rw_with_nv_combined(self) -> None:
        """Should convert RW | NV to 'read_write_nv'."""
        assert convert_access_to_enum(PROP_ACCESS_RW | PROP_ACCESS_NV) == "read_write_nv"

    def test_unknown_access(self) -> None:
        """Should return 'unknown' for invalid access flags."""
        assert convert_access_to_enum(0) == "unknown"


class TestConvertPropTypeToEnum:
    """Tests for convert_prop_type_to_enum function."""

    def test_bool(self) -> None:
        """Should convert BOOL to 'bool'."""
        assert convert_prop_type_to_enum(PROP_TYPE_BOOL) == "bool"

    def test_uint8(self) -> None:
        """Should convert UINT8 to 'uint8'."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT8) == "uint8"

    def test_uint16(self) -> None:
        """Should convert UINT16 to 'uint16'."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT16) == "uint16"

    def test_uint32(self) -> None:
        """Should convert UINT32 to 'uint32'."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT32) == "uint32"

    def test_int32(self) -> None:
        """Should convert INT32 to 'int32'."""
        assert convert_prop_type_to_enum(PROP_TYPE_INT32) == "int32"

    def test_uint64(self) -> None:
        """Should convert UINT64 to 'uint64'."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT64) == "uint64"

    def test_int64(self) -> None:
        """Should convert INT64 to 'int64'."""
        assert convert_prop_type_to_enum(PROP_TYPE_INT64) == "int64"

    def test_float(self) -> None:
        """Should convert FLOAT to 'float'."""
        assert convert_prop_type_to_enum(PROP_TYPE_FLOAT) == "float"

    def test_float_array(self) -> None:
        """Should convert FLOAT_ARRAY to 'float_array'."""
        assert convert_prop_type_to_enum(PROP_TYPE_FLOAT_ARRAY) == "float_array"

    def test_uint8_array(self) -> None:
        """Should convert UINT8_ARRAY to 'uint8_array' (e.g. node.featSets)."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT8_ARRAY) == "uint8_array"

    def test_uint64_array(self) -> None:
        """Should convert UINT64_ARRAY to 'uint64_array' (e.g. tagctl.tag_mac)."""
        assert convert_prop_type_to_enum(PROP_TYPE_UINT64_ARRAY) == "uint64_array"

    def test_unknown_type(self) -> None:
        """Should return 'unknown' for invalid type."""
        assert convert_prop_type_to_enum(99) == "unknown"


class TestGetAvailableFeatureSetsForNode:
    """Tests for get_available_feature_sets_for_node function."""

    def test_returns_matching_features(self) -> None:
        """Should return feature sets that exist on both node and in definitions."""
        node_features: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}, "tagctl": {}}
        all_features: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}, "tagctl": {}, "thrdnet": {}}
        result = get_available_feature_sets_for_node(node_features, all_features)
        assert set(result) == {NODE_SET, "envsns", "tagctl"}

    def test_excludes_undefined_features(self) -> None:
        """Should exclude features on node that aren't in definitions."""
        node_features: dict[str, dict[str, object]] = {NODE_SET: {}, "custom": {}}
        all_features: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}}
        result = get_available_feature_sets_for_node(node_features, all_features)
        assert result == [NODE_SET]

    def test_returns_empty_when_no_match(self) -> None:
        """Should return empty list when no features match."""
        node_features: dict[str, dict[str, object]] = {"custom": {}}
        all_features: dict[str, dict[str, object]] = {NODE_SET: {}, "envsns": {}}
        result = get_available_feature_sets_for_node(node_features, all_features)
        assert result == []

    def test_returns_empty_when_node_has_no_features(self) -> None:
        """Should return empty list when node has no features."""
        result = get_available_feature_sets_for_node({}, {NODE_SET: {}})
        assert result == []


class TestTextValidation:
    """PropType.TEXT (12): a str whose UTF-8 fits the node's buffer less its NUL."""

    def test_text_accepts_a_string_within_capacity(self) -> None:
        from src.core.devices.features.advanced.rules.advanced_business import validate_property_value_type

        assert validate_property_value_type("envsensor@0.3.0", 12, "set", text_capacity=40).valid
        assert validate_property_value_type("", 12, "set", text_capacity=40).valid
        assert validate_property_value_type("a" * 39, 12, "set", text_capacity=40).valid

    def test_text_refuses_over_capacity_and_non_strings(self) -> None:
        from src.core.devices.features.advanced.rules.advanced_business import validate_property_value_type

        over = validate_property_value_type("a" * 40, 12, "set", text_capacity=40)
        assert not over.valid
        assert "at most 39" in (over.error_message or "")
        assert not validate_property_value_type(5, 12, "set").valid
        assert not validate_property_value_type(None, 12, "set").valid

    def test_text_type_name(self) -> None:
        from src.core.devices.features.advanced.rules.advanced_business import convert_prop_type_to_enum

        assert convert_prop_type_to_enum(12) == "text"

    def test_desired_write_validation_uses_the_capacity(self) -> None:
        from src.core.devices.rules.validate_properties import validate_and_coerce_properties

        ok = validate_and_coerce_properties({"app": {"set": "envsensor@0.3.0"}})
        assert ok.valid_properties == {"app": {"set": "envsensor@0.3.0"}}
        assert not ok.failed_properties
        bad = validate_and_coerce_properties({"app": {"set": "x" * 40, "cur": "y"}})
        assert bad.valid_properties == {}
        assert any("at most 39" in m for m in bad.failed_properties["app"])
        assert any("read-only" in m for m in bad.failed_properties["app"])
