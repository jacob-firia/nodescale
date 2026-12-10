# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeStatusVariant discriminated union and status_label."""

from dataclasses import FrozenInstanceError
from typing import Any, ClassVar

import pytest

from src.core.devices import (
    Acknowledged,
    Alarm,
    Offline,
    Online,
    Pending,
    ReturnedToNormal,
    status_label,
)

pytestmark = pytest.mark.unit


class TestNodeStatusVariants:
    """Tests for NodeStatusVariant discriminated union variants."""

    def test_pending_type_field(self) -> None:
        s = Pending()
        assert s.type == "Pending"

    def test_online_type_field(self) -> None:
        s = Online()
        assert s.type == "Online"

    def test_offline_type_field(self) -> None:
        s = Offline()
        assert s.type == "Offline"

    def test_alarm_type_field(self) -> None:
        s = Alarm()
        assert s.type == "Alarm"

    def test_acknowledged_type_field(self) -> None:
        s = Acknowledged()
        assert s.type == "Acknowledged"

    def test_returned_to_normal_type_field(self) -> None:
        s = ReturnedToNormal()
        assert s.type == "RTN"

    def test_pending_is_frozen(self) -> None:
        s = Pending()
        with pytest.raises(FrozenInstanceError):
            s.type = "online"  # type: ignore[misc, assignment]

    def test_online_is_frozen(self) -> None:
        s = Online()
        with pytest.raises(FrozenInstanceError):
            s.type = "offline"  # type: ignore[misc, assignment]

    def test_offline_is_frozen(self) -> None:
        s = Offline()
        with pytest.raises(FrozenInstanceError):
            s.type = "online"  # type: ignore[misc, assignment]

    def test_alarm_is_frozen(self) -> None:
        s = Alarm()
        with pytest.raises(FrozenInstanceError):
            s.type = "online"  # type: ignore[misc, assignment]

    def test_acknowledged_is_frozen(self) -> None:
        s = Acknowledged()
        with pytest.raises(FrozenInstanceError):
            s.type = "online"  # type: ignore[misc, assignment]

    def test_returned_to_normal_is_frozen(self) -> None:
        s = ReturnedToNormal()
        with pytest.raises(FrozenInstanceError):
            s.type = "online"  # type: ignore[misc, assignment]


class TestStatusLabel:
    """Tests for status_label() function with all 6 variants."""

    def test_pending_label(self) -> None:
        assert status_label(Pending()) == "Pending"

    def test_online_label(self) -> None:
        assert status_label(Online()) == "Online"

    def test_offline_label(self) -> None:
        assert status_label(Offline()) == "Offline"

    def test_alarm_label(self) -> None:
        assert status_label(Alarm()) == "Alarm"

    def test_acknowledged_label(self) -> None:
        assert status_label(Acknowledged()) == "Acknowledged"

    def test_returned_to_normal_label(self) -> None:
        assert status_label(ReturnedToNormal()) == "RTN"


class TestStatusTypeValues:
    """Verify .type string values match legacy constants."""

    EXPECTED_TYPES: ClassVar[dict[type, str]] = {
        Pending: "Pending",
        Online: "Online",
        Offline: "Offline",
        Alarm: "Alarm",
        Acknowledged: "Acknowledged",
        ReturnedToNormal: "RTN",
    }

    @pytest.mark.parametrize(
        ("variant_cls", "expected_type"),
        [
            (Pending, "Pending"),
            (Online, "Online"),
            (Offline, "Offline"),
            (Alarm, "Alarm"),
            (Acknowledged, "Acknowledged"),
            (ReturnedToNormal, "RTN"),
        ],
    )
    def test_type_matches_legacy_constant(self, variant_cls: Any, expected_type: Any) -> None:
        assert variant_cls().type == expected_type
