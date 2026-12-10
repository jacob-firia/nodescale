# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Which of the two values a reader sees, and why it matters on the map.

Every reader of a device's stored configuration calls ``get_nv_view``. The sync
table holds two values per property, desired and reported, and the choice
between them is visible to an operator: it decides whether a marker they just
dragged stays where they put it.
"""

from __future__ import annotations

import pytest

from src.core.devices.node_queries import get_nv_view, get_position_nv_view
from src.core.devices.records import NodeConfig, PropertySyncEntry, PropertySyncSnapshot
from src.core.devices.rules.geo import resolve_node_latlng
from src.infrastructure.store.store import Store
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

_NODE = "node-1"


def _store(entries: dict[str, dict[str, PropertySyncEntry]] | None = None) -> Store:
    store = Store()
    store.register(NodeConfig, persistent=False)
    store.register(PropertySyncSnapshot, persistent=False)
    if entries is not None:
        store.put(PropertySyncSnapshot, _NODE, PropertySyncSnapshot(_NODE, entries))
    return store


class TestAnOutstandingTargetWins:
    def test_a_queued_position_is_not_masked_by_the_old_reported_one(self) -> None:
        """The marker snap-back, reproduced at the query that causes it.

        A device that is dark still has its last reported position on file. If
        that value outranks the target the operator just queued, the marker
        jumps back the moment the page refreshes — and stays there for as long
        as the device is away, which is exactly when nobody can explain it.
        """
        store = _store({NODE_SET: {"lat": PropertySyncEntry(desired=400_883_366, reported=0, sync_status="offline")}})

        assert get_nv_view(store, _NODE)[NODE_SET]["lat"] == 400_883_366

    @pytest.mark.parametrize("status", ["pending", "sent", "offline", "awaiting_verify", "out_of_sync"])
    def test_every_unconverged_status_shows_the_target(self, status: str) -> None:
        """ "Outstanding" is every state that is not "the device confirmed it"."""
        store = _store({"envsns": {"sample_interval": PropertySyncEntry(desired=2, reported=1, sync_status=status)}})

        assert get_nv_view(store, _NODE)["envsns"]["sample_interval"] == 2


class TestOtherwiseTheDeviceIsTheAuthority:
    def test_a_converged_property_shows_what_the_device_reported(self) -> None:
        """Once the device confirms, its own value is the one worth showing.

        They are equal by definition here, but reading the reported side means
        a later device-side change surfaces as itself rather than being hidden
        behind a target that has already been met.
        """
        store = _store({"envsns": {"sample_interval": PropertySyncEntry(desired=2, reported=2, sync_status="synced")}})

        assert get_nv_view(store, _NODE)["envsns"]["sample_interval"] == 2

    def test_a_property_with_no_target_shows_the_reported_value(self) -> None:
        store = _store({"pwr": {"htrTgtC": PropertySyncEntry(reported=5)}})

        assert get_nv_view(store, _NODE)["pwr"]["htrTgtC"] == 5

    def test_a_withdrawn_target_hands_the_property_back_to_the_device(self) -> None:
        """Cancel leaves the reported side behind; that is what should show."""
        store = _store({"envsns": {"sample_interval": PropertySyncEntry(reported=1)}})

        assert get_nv_view(store, _NODE)["envsns"]["sample_interval"] == 1


class TestTheNeverReportedFallback:
    def test_a_freshly_commissioned_device_is_still_placed(self) -> None:
        """Its position is written before it has ever echoed one back.

        A strict reported-only view would leave every new node unplaced until
        its next poll, which is the whole reason the fallback exists.
        """
        store = _store({NODE_SET: {"lat": PropertySyncEntry(desired=400_883_366, sync_status="synced")}})

        assert get_nv_view(store, _NODE)[NODE_SET]["lat"] == 400_883_366


class TestNothingToSay:
    def test_a_node_with_no_snapshot_is_empty_not_an_error(self) -> None:
        assert get_nv_view(_store(), _NODE) == {}

    def test_a_store_without_the_table_is_empty_not_an_error(self) -> None:
        store = Store()
        store.register(NodeConfig, persistent=False)

        assert get_nv_view(store, _NODE) == {}

    def test_an_entry_holding_neither_value_is_omitted(self) -> None:
        """An empty row is not a property worth reporting."""
        store = _store({NODE_SET: {"lat": PropertySyncEntry()}})

        assert get_nv_view(store, _NODE) == {}


class TestPositionIsResolvedFromTheTarget:
    """The map answers "where did the operator put it?", not "where is it?".

    Every other property resolves reported-first once a write has settled,
    because for a mode or a threshold the interesting fact is what the device
    is actually doing. Position is different in kind: ``node.lat``/``lon`` are
    a placement an operator makes on a map, and the device's own GPS is a
    measurement of where the hardware happens to be — accurate to metres at
    best, and on some units simply absent.

    Today the two agree, but only by accident: drift detection re-queues a
    changed position within the same poll pass, so the settled-value rule never
    gets to return the device's number. Take that away — which detached mode
    does — and the accident stops holding.
    """

    def test_a_settled_target_still_wins(self) -> None:
        """The assertion the target-first rule exists for.

        A SYNCED entry is exactly the case the general rule inverts: it hands
        back ``reported``. Position must not.
        """
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(desired=400_883_366, reported=400_000_000, sync_status="synced"),
                    "lon": PropertySyncEntry(desired=-400_876_540, reported=-400_000_000, sync_status="synced"),
                }
            }
        )

        view = get_position_nv_view(store, _NODE)

        assert view[NODE_SET]["lat"] == 400_883_366
        assert view[NODE_SET]["lon"] == -400_876_540

    def test_the_general_rule_is_left_alone(self) -> None:
        """Pins "``_effective_value`` is untouched" as a test, not a promise."""
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(desired=400_883_366, reported=400_000_000, sync_status="synced"),
                }
            }
        )

        assert get_nv_view(store, _NODE)[NODE_SET]["lat"] == 400_000_000

    def test_a_position_the_operator_never_set_still_shows(self) -> None:
        """The no-vanish guarantee: reported-only is better than no marker."""
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(reported=400_000_000),
                    "lon": PropertySyncEntry(reported=-400_000_000),
                }
            }
        )

        view = get_position_nv_view(store, _NODE)

        assert view[NODE_SET] == {"lat": 400_000_000, "lon": -400_000_000}

    def test_a_target_shows_before_the_device_has_ever_echoed_it(self) -> None:
        """A freshly commissioned device is on the map immediately."""
        store = _store({NODE_SET: {"lat": PropertySyncEntry(desired=400_883_366, sync_status="pending")}})

        assert get_position_nv_view(store, _NODE)[NODE_SET]["lat"] == 400_883_366

    def test_nothing_stored_reads_as_no_position(self) -> None:
        assert get_position_nv_view(_store(), _NODE) == {}
        assert resolve_node_latlng(get_position_nv_view(_store(), _NODE)) == (None, None)

    def test_a_store_without_the_sync_table_reads_as_no_position(self) -> None:
        """Not an error. The same answer a device that has never polled gives."""
        bare = Store()
        bare.register(NodeConfig, persistent=False)

        assert get_position_nv_view(bare, _NODE) == {}

    def test_only_the_two_position_properties_are_returned(self) -> None:
        """Callers pass this straight to ``resolve_node_latlng``.

        Returning the whole feature set would tempt a caller into reading a
        non-position property through the target-first rule, which is the
        reversal the rule exists to avoid making by accident.
        """
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(desired=400_883_366, sync_status="synced"),
                    "lon": PropertySyncEntry(desired=-400_876_540, sync_status="synced"),
                    "commissioned": PropertySyncEntry(desired=True, reported=False, sync_status="synced"),
                },
                "envsns": {"sample_interval": PropertySyncEntry(desired=2, reported=1, sync_status="synced")},
            }
        )

        assert get_position_nv_view(store, _NODE) == {NODE_SET: {"lat": 400_883_366, "lon": -400_876_540}}


class TestTheGeoRulesSurviveATargetSourcedValue:
    """``resolve_node_latlng`` is unchanged, so its rules must still hold."""

    def test_a_target_of_zero_on_both_axes_is_still_no_position(self) -> None:
        """Firmware's init value. Null Island is never a real site."""
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(desired=0, reported=400_000_000, sync_status="synced"),
                    "lon": PropertySyncEntry(desired=0, reported=-400_000_000, sync_status="synced"),
                }
            }
        )

        assert resolve_node_latlng(get_position_nv_view(store, _NODE)) == (None, None)

    def test_one_axis_alone_is_not_a_position(self) -> None:
        store = _store({NODE_SET: {"lat": PropertySyncEntry(desired=400_883_366, sync_status="synced")}})

        assert resolve_node_latlng(get_position_nv_view(store, _NODE)) == (None, None)

    def test_a_real_target_converts_to_degrees(self) -> None:
        """Decimicrodegrees in, degrees out — a degrees-valued writer here
        would put every marker within a metre of Null Island."""
        store = _store(
            {
                NODE_SET: {
                    "lat": PropertySyncEntry(desired=400_883_366, sync_status="synced"),
                    "lon": PropertySyncEntry(desired=-400_876_540, sync_status="synced"),
                }
            }
        )

        lat, lng = resolve_node_latlng(get_position_nv_view(store, _NODE))

        assert lat == pytest.approx(40.0883366)
        assert lng == pytest.approx(-40.087654)
