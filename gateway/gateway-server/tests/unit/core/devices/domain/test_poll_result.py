# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for PollResult, ConnectivityInfo, SyncStatus, and FeatureSetKey."""

from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from src.core.devices.feature_set_key import FeatureSetKey
from src.core.devices.poll_result import ConnectivityInfo, PollResult
from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit


class TestConnectivityInfo:
    """Tests for ConnectivityInfo frozen dataclass."""

    def test_construction(self) -> None:
        info = ConnectivityInfo(
            status="online",
            poll_count=10,
            response_count=9,
            failed_polls=0,
            last_seen=1000.0,
            uri="coap://[fe80::1]:5683",
        )
        assert info.status == "online"
        assert info.poll_count == 10
        assert info.response_count == 9
        assert info.failed_polls == 0
        assert info.last_seen == 1000.0
        assert info.uri == "coap://[fe80::1]:5683"

    def test_construction_with_none_last_seen(self) -> None:
        info = ConnectivityInfo(
            status="unknown",
            poll_count=0,
            response_count=0,
            failed_polls=0,
            last_seen=None,
            uri=None,
        )
        assert info.last_seen is None
        assert info.uri is None

    def test_is_frozen(self) -> None:
        info = ConnectivityInfo(
            status="online",
            poll_count=0,
            response_count=0,
            failed_polls=0,
            last_seen=None,
            uri=None,
        )
        with pytest.raises(FrozenInstanceError):
            info.status = "offline"  # type: ignore[misc]

    def test_equality(self) -> None:
        a = ConnectivityInfo(status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)
        b = ConnectivityInfo(status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)
        assert a == b

    def test_inequality(self) -> None:
        a = ConnectivityInfo(status="online", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)
        b = ConnectivityInfo(status="offline", poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)
        assert a != b


class TestPollResult:
    """Tests for PollResult frozen dataclass."""

    def _make_connectivity(self, *, status: str = "online", last_seen: float | None = 1000.0) -> ConnectivityInfo:
        return ConnectivityInfo(
            status=status,
            poll_count=5,
            response_count=5,
            failed_polls=0,
            last_seen=last_seen,
            uri=None,
        )

    def test_successful_result(self) -> None:
        connectivity = self._make_connectivity()
        result = PollResult(
            device_id="aa:bb:cc:dd:ee:ff",
            success=True,
            raw_data={NODE_SET: {"uptime": 123}},
            reason=None,
            connectivity=connectivity,
        )
        assert result.success is True
        assert result.raw_data is not None
        assert result.raw_data[NODE_SET]["uptime"] == 123
        assert result.reason is None

    def test_failed_result(self) -> None:
        connectivity = ConnectivityInfo(
            status="offline",
            poll_count=5,
            response_count=2,
            failed_polls=3,
            last_seen=900.0,
            uri=None,
        )
        result = PollResult(
            device_id="aa:bb:cc:dd:ee:ff",
            success=False,
            raw_data=None,
            reason="timeout",
            connectivity=connectivity,
        )
        assert result.success is False
        assert result.raw_data is None
        assert result.reason == "timeout"

    def test_is_frozen(self) -> None:
        result = PollResult(
            device_id="aa:bb:cc:dd:ee:ff",
            success=True,
            raw_data=None,
            reason=None,
            connectivity=self._make_connectivity(),
        )
        with pytest.raises(FrozenInstanceError):
            result.success = False  # type: ignore[misc]

    def test_device_id_preserved(self) -> None:
        result = PollResult(
            device_id="11:22:33:44:55:66",
            success=True,
            raw_data={},
            reason=None,
            connectivity=self._make_connectivity(),
        )
        assert result.device_id == "11:22:33:44:55:66"

    def test_is_full_defaults_to_false(self) -> None:
        result = PollResult(
            device_id="aa:bb:cc:dd:ee:ff",
            success=True,
            raw_data=None,
            reason=None,
            connectivity=self._make_connectivity(),
        )
        assert result.is_full is False

    def test_is_full_can_be_set_true(self) -> None:
        result = PollResult(
            device_id="aa:bb:cc:dd:ee:ff",
            success=True,
            raw_data=None,
            reason=None,
            connectivity=self._make_connectivity(),
            is_full=True,
        )
        assert result.is_full is True

    def test_is_full_participates_in_equality(self) -> None:
        conn = self._make_connectivity()
        a = PollResult(
            device_id="aa:bb:cc:dd:ee:ff", success=True, raw_data=None, reason=None, connectivity=conn, is_full=True
        )
        b = PollResult(
            device_id="aa:bb:cc:dd:ee:ff", success=True, raw_data=None, reason=None, connectivity=conn, is_full=False
        )
        assert a != b
        c = PollResult(
            device_id="aa:bb:cc:dd:ee:ff", success=True, raw_data=None, reason=None, connectivity=conn, is_full=True
        )
        assert a == c


class TestSyncStatus:
    """Tests for SyncStatus enum."""

    def test_all_values_exist(self) -> None:
        assert SyncStatus.SYNCED.value == "synced"
        assert SyncStatus.PENDING.value == "pending"
        assert SyncStatus.SENT.value == "sent"
        assert SyncStatus.ERROR.value == "error"
        assert SyncStatus.OFFLINE.value == "offline"

    def test_member_count(self) -> None:
        # Persistent writes: PENDING until echoed, then SYNCED; OFFLINE while
        # there is nobody to send to. One-shots add SENT and ERROR.
        assert len(SyncStatus) == 5

    def test_lookup_by_value(self) -> None:
        assert SyncStatus("synced") is SyncStatus.SYNCED
        assert SyncStatus("pending") is SyncStatus.PENDING

    def test_invalid_value_raises(self) -> None:
        with pytest.raises(ValueError, match="invalid"):
            SyncStatus("invalid")


class TestFeatureSetKey:
    """Tests for FeatureSetKey named tuple."""

    def test_construction(self) -> None:
        key = FeatureSetKey(device_id="aa:bb:cc:dd:ee:ff", feature_name=NODE_SET)
        assert key.device_id == "aa:bb:cc:dd:ee:ff"
        assert key.feature_name == NODE_SET

    def test_tuple_unpacking(self) -> None:
        key = FeatureSetKey(device_id="node-1", feature_name="envsns")
        device_id, feature_name = key
        assert device_id == "node-1"
        assert feature_name == "envsns"

    def test_equality(self) -> None:
        a = FeatureSetKey("node-1", NODE_SET)
        b = FeatureSetKey("node-1", NODE_SET)
        assert a == b

    def test_usable_as_dict_key(self) -> None:
        key = FeatureSetKey("node-1", NODE_SET)
        d: dict[FeatureSetKey, int] = {key: 42}
        assert d[FeatureSetKey("node-1", NODE_SET)] == 42

    def test_inequality_device_id(self) -> None:
        a = FeatureSetKey("node-1", NODE_SET)
        b = FeatureSetKey("node-2", NODE_SET)
        assert a != b

    def test_inequality_feature_name(self) -> None:
        a = FeatureSetKey("node-1", NODE_SET)
        b = FeatureSetKey("node-1", "envsns")
        assert a != b
