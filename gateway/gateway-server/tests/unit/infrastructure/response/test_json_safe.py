# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the JSON-safe value coercion helpers."""

import base64

from src.infrastructure.response.json_safe import json_safe_value


class TestJsonSafeValue:
    def test_bytes_become_base64(self) -> None:
        raw = bytes([0x10, 0xC1, 0x42])  # 0xc1 is not valid UTF-8
        assert json_safe_value(raw) == base64.b64encode(raw).decode("ascii")

    def test_bytearray_become_base64(self) -> None:
        raw = bytearray([0x00, 0xFF])
        assert json_safe_value(raw) == base64.b64encode(bytes(raw)).decode("ascii")

    def test_scalars_pass_through_unchanged(self) -> None:
        for value in (None, True, 0, -70, 3.14, "hello"):
            assert json_safe_value(value) == value

    def test_recurses_into_nested_containers(self) -> None:
        raw = bytes([0xC1])
        result = json_safe_value({"a": [raw, 1], "b": {"c": raw}})
        b64 = base64.b64encode(raw).decode("ascii")
        assert result == {"a": [b64, 1], "b": {"c": b64}}

    def test_property_mapping_with_bytes(self) -> None:
        # The shape the event-log route passes: a {prop_name: value} mapping.
        raw = bytes([0xC1, 0x42])
        result = json_safe_value({"trace": raw, "sweep_id": 1})
        assert result == {"trace": base64.b64encode(raw).decode("ascii"), "sweep_id": 1}

    def test_none_and_empty_pass_through(self) -> None:
        assert json_safe_value(None) is None
        assert json_safe_value({}) == {}
