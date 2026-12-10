# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""One fixture, every surface: the device wins, and they all say so.

The device is the record of service. This test stages a split — the gateway
record says commissioned, the node reports it is not — and walks every
surface that answers "is this device commissioned?". The point is not that any
one of them is right; it is that they agree, because a split between them is
the defect.
"""

from __future__ import annotations

import pytest

from src.core.commissioning.use_cases.queries.get_commissioning_summary import _count_configs
from src.core.devices.constants.commissioned_property import (
    COMMISSIONED_FEATURE_SET,
    COMMISSIONED_PROPERTY,
)
from src.core.devices.node_queries import get_commissioned, get_commissioned_device_ids
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.use_cases.queries.build_device_summary import build_device_summary
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

_NODE = "node-1"
_DEVICE = "AA:BB:CC:DD:EE:FF"


def _store(*, stamped: bool, device_reports: bool | None) -> Store:
    """A store where the record's history and the device can disagree.

    ``stamped`` is the record's commissioning *history* — the who and when a
    past commissioning left behind. It is deliberately not an opinion
    about current service: the record has carried no such flag since the
    ``is_commissioned`` column was dropped, and staging a stamp on a device
    that reports false is exactly the field shape this test exists for.
    """
    store = Store()
    store.register(NodeConfig, persistent=False)
    store.register(PropertySyncSnapshot, persistent=False)
    store.put(
        NodeConfig,
        _NODE,
        NodeConfig(
            node_id=_NODE,
            device_id=_DEVICE,
            name="Row 12",
            commissioned_at=1_700_000_000.0 if stamped else None,
            commissioned_by="operator@example.com" if stamped else None,
        ),
        source="test_setup",
    )
    entries: dict[str, dict[str, PropertySyncEntry]] = {}
    if device_reports is not None:
        entries = {
            COMMISSIONED_FEATURE_SET: {
                COMMISSIONED_PROPERTY: PropertySyncEntry(reported=device_reports, sync_status="synced")
            }
        }
    store.put(PropertySyncSnapshot, _NODE, PropertySyncSnapshot(_NODE, entries), source="test_setup")
    return store


class TestTheRecordDoesNotDecide:
    """Record stamped commissioned, device reporting false — the field shape."""

    def test_the_record_carries_no_commissioned_flag_at_all(self) -> None:
        """The record has no field a surface could answer from.

        Adding the field would let a surface answer from the record, and
        nothing else in the suite would notice until two answers diverged on a
        running site.
        """
        config = NodeConfig(node_id=_NODE, device_id=_DEVICE, name="Row 12")
        assert not hasattr(config, "is_commissioned")

    def test_the_helper_sides_with_the_device(self) -> None:
        store = _store(stamped=True, device_reports=False)
        assert get_commissioned(store, _NODE) is False

    def test_the_device_summary_sides_with_the_device(self) -> None:
        store = _store(stamped=True, device_reports=False)
        config = store.get(NodeConfig, _NODE)
        summary = build_device_summary(
            config,
            None,
            {},
            commissioned=get_commissioned(store, _NODE),
        )
        assert summary.is_commissioned is False

    def test_the_kpi_tiles_side_with_the_device(self) -> None:
        store = _store(stamped=True, device_reports=False)
        assert _count_configs(store, None, None, commissioned=True) == 0
        assert _count_configs(store, None, None, commissioned=False) == 1

    def test_the_wizard_roster_still_offers_the_row(self) -> None:
        """A device that says it is not commissioned belongs in the pending list."""
        store = _store(stamped=True, device_reports=False)
        assert get_commissioned_device_ids(store) == set()


class TestNoneIsNotFalse:
    """Firmware older than the flag reports nothing, which is its own answer."""

    def test_the_helper_preserves_none(self) -> None:
        store = _store(stamped=True, device_reports=None)
        assert get_commissioned(store, _NODE) is None

    def test_the_device_summary_preserves_none(self) -> None:
        store = _store(stamped=True, device_reports=None)
        config = store.get(NodeConfig, _NODE)
        summary = build_device_summary(
            config,
            None,
            {},
            commissioned=get_commissioned(store, _NODE),
        )
        assert summary.is_commissioned is None

    def test_none_counts_as_neither_commissioned_nor_pending(self) -> None:
        """Coercing it either way is a fleet-wide false statement, not a default."""
        store = _store(stamped=True, device_reports=None)
        assert _count_configs(store, None, None, commissioned=True) == 0
        assert _count_configs(store, None, None, commissioned=False) == 0


class TestAgreementIsTheWholePoint:
    def test_a_device_that_says_yes_is_commissioned_everywhere(self) -> None:
        store = _store(stamped=False, device_reports=True)
        config = store.get(NodeConfig, _NODE)

        assert get_commissioned(store, _NODE) is True
        assert (
            build_device_summary(config, None, {}, commissioned=get_commissioned(store, _NODE)).is_commissioned
            is True
        )
        assert _count_configs(store, None, None, commissioned=True) == 1
        assert get_commissioned_device_ids(store) == {_DEVICE}
