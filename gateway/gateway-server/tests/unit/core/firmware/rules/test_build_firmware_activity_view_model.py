# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Tests for build_external_fw_activity (pure builder)."""

import pytest


def _build(node_data, *, is_online=True):
    from src.core.firmware.rules.build_firmware_activity_view_model import (
        build_external_fw_activity,
    )

    return build_external_fw_activity(
        node_data=node_data,
        node_id="wp1",
        device_name="Row 12",
        mac_address="AA:BB:CC:DD:EE:01",
        is_online=is_online,
    )


@pytest.mark.unit
def test_in_progress_main_yields_single_item() -> None:
    items = _build({"fwMainCur": 1.4, "fwMainSet": 1.5, "fwMainPct": 42})
    assert len(items) == 1
    item = items[0]
    assert item.processor == "main"
    assert item.activity_kind == "in_progress"
    assert item.progress_percent == 42
    assert item.current_version == 1.4
    assert item.target_version == 1.5
    assert item.mac_address == "AA:BB:CC:DD:EE:01"
    assert item.is_online is True


@pytest.mark.unit
def test_version_drift_when_set_differs_and_not_in_progress() -> None:
    items = _build({"fwMainCur": 0.9, "fwMainSet": 1.5, "fwMainPct": 0})
    assert len(items) == 1
    assert items[0].activity_kind == "version_drift"
    assert items[0].progress_percent is None
    assert items[0].current_version == 0.9
    assert items[0].target_version == 1.5


@pytest.mark.unit
def test_coproc_sentinel_current_zero_is_not_activity() -> None:
    # fwCoprocCur == 0.0 means coproc comms not yet established — not drift.
    items = _build({"fwCoprocCur": 0.0, "fwCoprocSet": 2.1, "fwCoprocPct": 0})
    assert items == []


@pytest.mark.unit
def test_idle_and_up_to_date_yields_nothing() -> None:
    items = _build(
        {"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 0, "fwCoprocCur": 2.1, "fwCoprocSet": 2.1, "fwCoprocPct": 0}
    )
    assert items == []


@pytest.mark.unit
def test_both_processors_in_progress_yields_two_items() -> None:
    items = _build(
        {
            "fwMainCur": 1.4,
            "fwMainSet": 1.5,
            "fwMainPct": 30,
            "fwCoprocCur": 2.0,
            "fwCoprocSet": 2.1,
            "fwCoprocPct": 70,
        }
    )
    assert {i.processor for i in items} == {"main", "coproc"}
    assert all(i.activity_kind == "in_progress" for i in items)


@pytest.mark.unit
def test_missing_or_none_node_data_yields_nothing() -> None:
    assert _build(None) == []
    assert _build({}) == []


@pytest.mark.unit
def test_pct_100_is_not_in_progress() -> None:
    # 100 means complete; only 1..99 is in_progress. With cur==set there is no drift.
    items = _build({"fwMainCur": 1.5, "fwMainSet": 1.5, "fwMainPct": 100})
    assert items == []


@pytest.mark.unit
def test_multicast_enrollment_is_not_external_activity() -> None:
    """A negative goal is a multicast campaign's enrollment; its progress lives on the Multicast tab."""
    assert _build({"fwMainCur": 7.0, "fwMainSet": -7.1, "fwMainPct": 42}) == []
    assert _build({"fwMainCur": 7.0, "fwMainSet": -7.1, "fwMainPct": 0}) == []
