# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A one-shot that missed its moment fails; it does not wait for a better one.

The gateway calls ``MeshCompatSyncManager.mark_properties_offline()`` whenever a
poll fails against an OFFLINE node. On the UNKNOWN→OFFLINE path the status
observer never fires (``record_failed_poll`` reports no transition), so this
compat call is the *only* offline signal the PSM gets — which makes it the
place where identify's ``do_id`` can go wrong in two different ways.

It could report success for nothing: a never-sent fire-and-forget write marked
SYNCED with no CoAP write ever having happened, so the UI would say "ID mode
confirmed" for LEDs that never lit. Or it could be sent on rejoin: an identify is a
statement about *now*, and a tech who pressed the button and walked to the next
row does not want LEDs coming on behind them minutes later, next to someone who
did not ask. So the write is failed here instead. These tests pin both halves —
the one-shot ends in ERROR rather than parked, and a rejoin does not resurrect
it — while a standing RW_NV setting still parks and still comes back.
"""

from __future__ import annotations

import pytest

from src.core.devices.use_cases.commands.commands_domain import (
    ONE_SHOT_UNDELIVERED_MESSAGE,
    SyncStatus,
)
from src.core.devices.use_cases.property_sync_manager import (
    MeshCompatSyncManager,
    PropertySyncManager,
)
from src.mesh.features_desc import NODE_SET

DEVICE = "AA:BB:CC:DD:EE:FF"


def _make_pair() -> tuple[PropertySyncManager, MeshCompatSyncManager]:
    psm = PropertySyncManager(DEVICE)
    return psm, MeshCompatSyncManager(psm, node_status_ref=None)


@pytest.mark.unit
def test_the_offline_signal_still_reaches_the_manager() -> None:
    """The compat path is the only offline signal on UNKNOWN→OFFLINE.

    Whatever it then does per property, it must first register that the device
    is gone — everything else here depends on that flag being set.
    """
    psm, compat = _make_pair()
    psm.set_desired_property(NODE_SET, "do_id", True)

    compat.mark_properties_offline()

    assert psm._is_offline is True


@pytest.mark.unit
def test_a_one_shot_is_failed_rather_than_parked() -> None:
    psm, compat = _make_pair()
    psm.set_desired_property(NODE_SET, "do_id", True)

    compat.mark_properties_offline()

    state = psm.get_property_sync_state(NODE_SET, "do_id")
    assert state is not None
    assert state.sync_status == SyncStatus.ERROR, (
        f"a one-shot to a device that is gone must get a verdict, not a parking " f"space; got {state.sync_status}"
    )
    assert state.error_message == ONE_SHOT_UNDELIVERED_MESSAGE


@pytest.mark.unit
def test_a_rejoin_does_not_resurrect_a_failed_one_shot() -> None:
    """The hours-later identify, which is the whole point of failing a one-shot.

    The device coming back is not a reason to fire a command whose moment has
    passed. The operator asked for it then, was told it did not happen, and is
    the one who decides whether to ask again.
    """
    psm, compat = _make_pair()
    psm.set_desired_property(NODE_SET, "do_id", True)
    compat.mark_properties_offline()

    psm.handle_node_status_change(is_offline=False)

    state = psm.get_property_sync_state(NODE_SET, "do_id")
    assert state is not None
    assert (
        state.sync_status == SyncStatus.ERROR
    ), f"the rejoin re-queued a one-shot that had already been failed; got {state.sync_status}"


@pytest.mark.unit
def test_a_failed_one_shot_is_never_reported_as_delivered() -> None:
    """A one-shot write sent while the node is offline is never reported as delivered.

    Rejoin, then the first poll response is processed. Whatever else happens,
    the one thing this must never say is that the write landed — the LEDs
    never lit and the operator must not be told they did.
    """
    psm, compat = _make_pair()
    psm.set_desired_property(NODE_SET, "do_id", True)
    compat.mark_properties_offline()

    psm.handle_node_status_change(is_offline=False)
    psm.process_reported_values({NODE_SET: {"do_id": False, "uptime": 5}})

    state = psm.get_property_sync_state(NODE_SET, "do_id")
    assert state is not None
    assert state.sync_status != SyncStatus.SYNCED, "a fire-and-forget write that was never sent must not report SYNCED"
    assert state.sync_status == SyncStatus.ERROR


@pytest.mark.unit
def test_a_standing_setting_still_parks_and_still_comes_back() -> None:
    """The other half of the rule: RW_NV behaviour is untouched.

    "Sample every 30 s" is still true when the device returns, so it waits
    and is delivered without the operator doing anything.
    """
    psm, compat = _make_pair()
    psm.set_desired_property("envsns", "sample_interval", 30)

    compat.mark_properties_offline()

    state = psm.get_property_sync_state("envsns", "sample_interval")
    assert state is not None
    assert state.sync_status == SyncStatus.OFFLINE

    psm.handle_node_status_change(is_offline=False)
    assert state.sync_status == SyncStatus.PENDING
