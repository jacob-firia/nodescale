# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A node application's refusal of a write (app.wrRefused) in the sync manager.

The node's application judges a set's group as a whole and, refusing it, keeps
the old values. A refusal it remembers is given again, silently, to the same
value, so the gateway holds that value back until the operator asks for a
different one. One it does not remember (254, 255) may go the other way next
time, so that value keeps riding the poll. Either way the property stays
PENDING and reads as stuck with the code.
"""

from __future__ import annotations

import pytest

from src.core.devices.rules.property_stuck import compute_stuck
from src.core.devices.use_cases.commands.commands_domain import SyncStatus
from src.core.devices.use_cases.property_sync_manager import PropertySyncManager

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"
FS = "envsns"
BAD = {"temp_high": -30.0, "temp_low": -1.0}


def _sent(manager: PropertySyncManager, values: dict[str, float]) -> None:
    for prop, value in values.items():
        manager.set_desired_property(FS, prop, value)
    manager.mark_properties_delivered({FS: dict(values)})


def _state(manager: PropertySyncManager, prop: str):
    state = manager.get_property_sync_state(FS, prop)
    assert state is not None
    return state


class TestHeldRefusal:
    def test_a_remembered_refusal_holds_the_value_back(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)

        tagged = manager.mark_app_refused(FS, 2, held=True)

        assert sorted(tagged) == ["temp_high", "temp_low"]
        assert manager.get_pending_desired_data() == {}
        for prop in BAD:
            state = _state(manager, prop)
            assert state.sync_status == SyncStatus.PENDING
            assert state.app_refused_code == 2

    def test_an_unremembered_refusal_keeps_riding_the_poll(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)

        manager.mark_app_refused(FS, 254, held=False)

        assert manager.get_pending_desired_data() == {FS: BAD}
        assert _state(manager, "temp_high").app_refused_code == 254

    def test_a_write_not_yet_sent_is_not_tagged(self) -> None:
        """The node has not judged it, so the refusal is not about it."""
        manager = PropertySyncManager(MAC)
        manager.set_desired_property(FS, "temp_high", -30.0)

        assert manager.mark_app_refused(FS, 2, held=True) == []
        assert manager.get_pending_desired_data() == {FS: {"temp_high": -30.0}}

    def test_a_different_value_clears_the_refusal_and_is_sent(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)
        manager.mark_app_refused(FS, 2, held=True)

        manager.set_desired_property(FS, "temp_low", -0.5)

        assert _state(manager, "temp_low").app_refused_code is None
        # The held temp_high goes too: the node judges the group whole.
        assert manager.get_pending_desired_data() == {FS: {"temp_high": -30.0, "temp_low": -0.5}}

    def test_asking_again_for_the_refused_value_keeps_the_refusal(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)
        manager.mark_app_refused(FS, 2, held=True)

        manager.set_desired_property(FS, "temp_low", -1.0)

        assert _state(manager, "temp_low").app_refused_code == 2
        assert manager.get_pending_desired_data() == {}

    def test_a_held_refusal_survives_a_successful_poll(self) -> None:
        """Unlike a CoAP refusal, it is about the value, not the last send."""
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)
        manager.mark_app_refused(FS, 2, held=True)
        manager.set_desired_property(FS, "motOlTmo", 5)

        manager.mark_properties_delivered({FS: {"motOlTmo": 5, **BAD}})

        assert _state(manager, "temp_high").app_refused_code == 2

    def test_convergence_clears_it(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)
        manager.mark_app_refused(FS, 2, held=True)

        manager.process_reported_values({FS: dict(BAD)})

        state = _state(manager, "temp_high")
        assert state.sync_status == SyncStatus.SYNCED
        assert state.app_refused_code is None

    def test_forgetting_sends_the_values_again(self) -> None:
        manager = PropertySyncManager(MAC)
        _sent(manager, BAD)
        manager.mark_app_refused(FS, 2, held=True)

        assert manager.forget_app_refusals() == 2

        assert manager.get_pending_desired_data() == {FS: BAD}
        assert _state(manager, "temp_high").app_refused_code is None

    def test_a_drifted_value_requeued_is_not_tagged(self) -> None:
        """Its last send was of an episode the node took; it has not judged this one."""
        manager = PropertySyncManager(MAC)
        _sent(manager, {"motOlTmo": 5})
        manager.process_reported_values({FS: {"motOlTmo": 5}})
        assert _state(manager, "motOlTmo").sync_status == SyncStatus.SYNCED

        manager.process_reported_values({FS: {"motOlTmo": 9}})
        assert _state(manager, "motOlTmo").sync_status == SyncStatus.PENDING

        assert manager.mark_app_refused(FS, 2, held=True) == []
        assert manager.get_pending_desired_data() == {FS: {"motOlTmo": 5}}


class TestStuckReason:
    def test_an_application_refusal_is_stuck_at_once_with_its_code(self) -> None:
        assert compute_stuck(
            is_pending=True,
            is_online=True,
            is_persistent=True,
            seconds_pending=0.0,
            poll_interval_sec=5.0,
            app_refused_code=2,
        ) == (True, "refused: code 2")

    def test_an_offline_device_is_still_not_stuck(self) -> None:
        assert compute_stuck(
            is_pending=True,
            is_online=False,
            is_persistent=True,
            seconds_pending=600.0,
            poll_interval_sec=5.0,
            app_refused_code=2,
        ) == (False, None)
