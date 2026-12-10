# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the shared MAC48 format/parse helpers."""

from __future__ import annotations

import pytest

from src.core.shared.mac48 import format_mac48, parse_mac48

pytestmark = pytest.mark.unit


class TestFormatMac48:
    def test_formats_lowercase_colon_hex(self) -> None:
        assert format_mac48(0x001122334455) == "00:11:22:33:44:55"
        assert format_mac48(0xAABBCCDDEEFF) == "aa:bb:cc:dd:ee:ff"

    def test_masks_to_48_bits(self) -> None:
        assert format_mac48(0xFF_AABBCCDDEEFF) == "aa:bb:cc:dd:ee:ff"


class TestParseMac48:
    def test_round_trips_format(self) -> None:
        for value in (0x0, 0x001122334455, 0xAABBCCDDEEFF, 0xFFFFFFFFFFFF):
            assert parse_mac48(format_mac48(value)) == value

    def test_accepts_uppercase_and_dashes(self) -> None:
        assert parse_mac48("AA:BB:CC:DD:EE:FF") == 0xAABBCCDDEEFF
        assert parse_mac48("aa-bb-cc-dd-ee-ff") == 0xAABBCCDDEEFF

    @pytest.mark.parametrize(
        "bad",
        ["", "nonsense", "00:11:22:33:44", "00:11:22:33:44:55:66", "00:11:22:33:44:5g"],
    )
    def test_rejects_malformed(self, bad: str) -> None:
        assert parse_mac48(bad) is None
