# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

import pytest

from src.core.devices.entities.connectivity_entity import ConnectivityEntity


@pytest.mark.unit
class TestConnectivityEntity:
    def test_from_raw_online(self) -> None:
        entity = ConnectivityEntity.from_raw(
            status="online",
            poll_count=10,
            response_count=9,
            failed_polls=0,
            last_seen=1000.0,
            uri="coap://[fe80::1]:5683",
            rssi=-45,
        )
        assert entity.is_online is True
        assert entity.is_offline is False
        assert entity.poll_success_rate == pytest.approx(0.9)
        assert entity.rssi == -45

    def test_from_raw_offline(self) -> None:
        entity = ConnectivityEntity.from_raw(
            status="offline",
            poll_count=10,
            response_count=7,
            failed_polls=3,
            last_seen=900.0,
            uri="coap://[fe80::1]:5683",
            rssi=-255,
        )
        assert entity.is_online is False
        assert entity.is_offline is True

    def test_zero_polls_success_rate(self) -> None:
        entity = ConnectivityEntity.from_raw(
            status="unknown",
            poll_count=0,
            response_count=0,
            failed_polls=0,
            last_seen=None,
            uri=None,
            rssi=-255,
        )
        assert entity.poll_success_rate == 0.0

    def test_is_frozen(self) -> None:
        entity = ConnectivityEntity.from_raw(
            status="online",
            poll_count=1,
            response_count=1,
            failed_polls=0,
            last_seen=1.0,
            uri=None,
            rssi=-255,
        )
        with pytest.raises(AttributeError):
            entity.status = "offline"  # type: ignore[misc]
