# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A snapshot value serializes whatever a node reports, byte strings included."""

from __future__ import annotations

import base64

from src.core.devices.schemas.site_snapshot import SnapshotValue


def test_a_byte_string_value_is_served_as_base64() -> None:
    raw = b"\x00\xd8\xff\x10"
    value = SnapshotValue.model_construct(value=raw, desired={"regs": [raw]}, label=None, unit=None)
    assert value.model_dump(mode="json", by_alias=True) == {
        "value": base64.b64encode(raw).decode("ascii"),
        "desired": {"regs": [base64.b64encode(raw).decode("ascii")]},
    }


def test_empty_fields_are_left_out() -> None:
    assert SnapshotValue(value=21.5, unit="°C").model_dump(mode="json", by_alias=True) == {"value": 21.5, "unit": "°C"}
