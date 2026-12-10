# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for NodeEntity."""

from typing import Any

import pytest

from src.core.devices.entities.node_entity import NodeEntity, rssi_to_percent

pytestmark = pytest.mark.unit


def _full_node_data() -> dict[str, Any]:
    """Return a complete node feature-set dict with camelCase keys."""
    return {
        "uptime": 86400,
        "meshRssi": -65,
        "sysTmp": 42.5,
        "do_id": False,
        "fwMainCur": 1.3,
        "fwMainSet": 1.3,
        "fwMainPct": 0,
        "fwCoprocCur": 2.1,
        "fwCoprocSet": 2.1,
        "fwCoprocPct": 0,
        "utcSync": True,
        "lat": 335000000,
        "lon": -1117000000,
        "elevation": 350000,
        "alarm": 0,
        "alarms_active": 0,
        "alarms_rtn": 0,
    }


class TestNodeEntity:
    """Tests for NodeEntity frozen dataclass."""

    def test_full_valid_data(self) -> None:
        """All fields populated correctly from a complete feature dict."""
        data = _full_node_data()
        entity = NodeEntity.from_feature_data(data)

        assert entity.uptime == 86400
        assert entity.mesh_rssi == -65
        assert entity.sys_temp == 42.5
        assert entity.do_id is False
        assert entity.fw_main_cur == 1.3
        assert entity.fw_main_set == 1.3
        assert entity.fw_main_pct == 0
        assert entity.fw_coproc_cur == 2.1
        assert entity.fw_coproc_set == 2.1
        assert entity.fw_coproc_pct == 0
        assert entity.utc_sync is True
        assert entity.lat == 335000000
        assert entity.lon == -1117000000
        assert entity.elevation == 350000
        assert entity.alarm_state == 0
        assert entity.alarms_active == 0
        assert entity.alarms_rtn == 0

    def test_empty_dict_safe_defaults(self) -> None:
        """An empty dict produces safe defaults -- no KeyError."""
        entity = NodeEntity.from_feature_data({})

        assert entity.uptime == 0
        assert entity.mesh_rssi == -255
        assert entity.sys_temp == 0.0
        assert entity.do_id is False
        assert entity.fw_main_cur is None
        assert entity.fw_main_set is None
        assert entity.fw_main_pct == 0
        assert entity.fw_coproc_cur is None
        assert entity.fw_coproc_set is None
        assert entity.fw_coproc_pct == 0
        assert entity.utc_sync is False
        assert entity.lat == 0
        assert entity.lon == 0
        assert entity.elevation == 0
        assert entity.alarm_state == 0
        assert entity.alarms_active == 0
        assert entity.alarms_rtn == 0

    def test_firmware_update_available_main(self) -> None:
        """Main SoC update detected when set version differs from current."""
        data = _full_node_data()
        data["fwMainCur"] = 1.2
        data["fwMainSet"] = 1.3
        entity = NodeEntity.from_feature_data(data)

        assert entity.fw_main_update_available is True
        assert entity.fw_coproc_update_available is False

    def test_firmware_update_available_coproc(self) -> None:
        """Coprocessor update detected when set version differs from current."""
        data = _full_node_data()
        data["fwCoprocCur"] = 2.0
        data["fwCoprocSet"] = 2.1
        entity = NodeEntity.from_feature_data(data)

        assert entity.fw_coproc_update_available is True
        assert entity.fw_main_update_available is False

    def test_firmware_update_not_available_when_zero_set(self) -> None:
        """No update when set version is 0 (unset)."""
        data = _full_node_data()
        data["fwMainSet"] = 0.0
        entity = NodeEntity.from_feature_data(data)

        assert entity.fw_main_update_available is False

    def test_location_set_nonzero_lat(self) -> None:
        """Location is set when lat is nonzero."""
        data = _full_node_data()
        data["lat"] = 335000000
        data["lon"] = 0
        entity = NodeEntity.from_feature_data(data)

        assert entity.location_set is True

    def test_location_set_nonzero_lon(self) -> None:
        """Location is set when lon is nonzero."""
        data = _full_node_data()
        data["lat"] = 0
        data["lon"] = -1117000000
        entity = NodeEntity.from_feature_data(data)

        assert entity.location_set is True

    def test_location_not_set_when_both_zero(self) -> None:
        """Location is not set when both lat and lon are zero."""
        data = _full_node_data()
        data["lat"] = 0
        data["lon"] = 0
        entity = NodeEntity.from_feature_data(data)

        assert entity.location_set is False

    def test_identify_mode(self) -> None:
        """is_identified reflects do_id flag."""
        data = _full_node_data()
        data["do_id"] = True
        entity = NodeEntity.from_feature_data(data)

        assert entity.is_identified is True

    def test_identify_mode_off(self) -> None:
        """is_identified is False when do_id is False."""
        data = _full_node_data()
        data["do_id"] = False
        entity = NodeEntity.from_feature_data(data)

        assert entity.is_identified is False

    def test_active_alarm_from_bitmask(self) -> None:
        """has_active_alarm is True when any alarm bit is set."""
        data = _full_node_data()
        data["alarms_active"] = 0b0001  # bit 0 = NODE_ALM_LOWBATT
        entity = NodeEntity.from_feature_data(data)

        assert entity.has_active_alarm is True

    def test_no_active_alarm(self) -> None:
        """has_active_alarm is False when bitmask is zero."""
        data = _full_node_data()
        data["alarms_active"] = 0
        entity = NodeEntity.from_feature_data(data)

        assert entity.has_active_alarm is False

    def test_frozen_immutability(self) -> None:
        """Frozen dataclass rejects attribute mutation."""
        entity = NodeEntity.from_feature_data(_full_node_data())

        with pytest.raises(AttributeError):
            entity.uptime = 999  # type: ignore[misc]


class TestRssiToPercent:
    """Tests for the rssi_to_percent conversion function.

    Mirrors the frontend's rssiToPercent() in device.rules.ts:
    log10(1+9x) curve, dBm range [-95, -10] → percentage [10, 100].
    """

    def test_none_returns_none(self) -> None:
        assert rssi_to_percent(None) is None

    def test_strongest_signal(self) -> None:
        """RSSI at -10 dBm (max) → 100%."""
        assert rssi_to_percent(-10) == 100

    def test_weakest_signal(self) -> None:
        """RSSI at -95 dBm (min) → 10%."""
        assert rssi_to_percent(-95) == 10

    def test_above_max_clamped(self) -> None:
        """RSSI above -10 dBm → clamped to 100%."""
        assert rssi_to_percent(0) == 100

    def test_below_min_clamped(self) -> None:
        """RSSI below -95 dBm → clamped to 10%."""
        assert rssi_to_percent(-120) == 10

    def test_midrange_value(self) -> None:
        """RSSI at -52 dBm → somewhere in the middle (log curve)."""
        result = rssi_to_percent(-52)
        assert result is not None
        assert 50 <= result <= 90  # log curve compresses top end

    def test_typical_good_signal(self) -> None:
        """RSSI at -65 dBm (typical good signal) → reasonable percentage."""
        result = rssi_to_percent(-65)
        assert result is not None
        assert 40 <= result <= 80

    def test_returns_integer(self) -> None:
        """Result is always a rounded integer."""
        result = rssi_to_percent(-50)
        assert isinstance(result, int)


@pytest.mark.unit
class TestComputeSignalStrength:
    def test_returns_none_when_no_polls(self) -> None:
        from types import SimpleNamespace

        from src.core.devices.entities.node_entity import compute_signal_strength

        conn = SimpleNamespace(poll_count=0, response_count=0)
        assert compute_signal_strength(conn) is None

    def test_returns_percentage_when_polls_exist(self) -> None:
        from types import SimpleNamespace

        from src.core.devices.entities.node_entity import compute_signal_strength

        conn = SimpleNamespace(poll_count=100, response_count=95)
        assert compute_signal_strength(conn) == 95

    def test_returns_zero_when_no_responses(self) -> None:
        from types import SimpleNamespace

        from src.core.devices.entities.node_entity import compute_signal_strength

        conn = SimpleNamespace(poll_count=10, response_count=0)
        assert compute_signal_strength(conn) == 0

    def test_returns_none_when_conn_is_none(self) -> None:
        from src.core.devices.entities.node_entity import compute_signal_strength

        assert compute_signal_strength(None) is None

    def test_truncates_not_rounds(self) -> None:
        from types import SimpleNamespace

        from src.core.devices.entities.node_entity import compute_signal_strength

        # 2/3 * 100 = 66.666... → int-truncate gives 66, not round-to-67
        conn = SimpleNamespace(poll_count=3, response_count=2)
        assert compute_signal_strength(conn) == 66
