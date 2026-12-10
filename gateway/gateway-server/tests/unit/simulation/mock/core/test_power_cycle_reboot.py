# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Honest mock power-cycle reboot.

``MockNode.reboot()`` must do what real firmware does on power-up: non-NV
writable props return to their features_desc boot values, NV props survive,
``node.uptime`` restarts, pending one-shots die with the old boot. The
volatile-prop table is checked against the registry so an entry can never
silently point at an NV or read-only prop.
"""

from __future__ import annotations

import asyncio
from unittest.mock import Mock, patch

import pytest

from src.mesh.feature_encoder import PropAccess
from src.mesh.features_desc import NODE_SET, get_registry
from src.simulation.mock.core.base_node import MockNode, _prop_boot_value

pytestmark = pytest.mark.unit

# Non-boot values to drive each volatile prop away from its boot value before
# rebooting. Keyed the same way as MockNode._VOLATILE_PROP_ATTRS.
_NON_BOOT_VALUES: dict[tuple[str, str], object] = {
    (NODE_SET, "do_id"): True,
    (NODE_SET, "ledA1"): True,
    (NODE_SET, "ledA2"): True,
    (NODE_SET, "ledB1"): True,
}


def _make_node() -> MockNode:
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("tst_node-99", mock_rpc, mock_udp)


def test_volatile_table_matches_the_registry() -> None:
    """Every table entry names a real, writable, non-NV prop with a real attr."""
    node = _make_node()
    for (fs_name, prop_name), attr in MockNode._VOLATILE_PROP_ATTRS.items():
        prop = next(
            (p for p in get_registry().features[fs_name].properties if p.name == prop_name),
            None,
        )
        assert prop is not None, f"{fs_name}.{prop_name} is not in the registry"
        assert prop.access & PropAccess.WRITE, f"{fs_name}.{prop_name} is not writable"
        assert not (prop.access & PropAccess.NV), (
            f"{fs_name}.{prop_name} is NV — an NV prop must survive a reboot, "
            "so it does not belong in _VOLATILE_PROP_ATTRS"
        )
        assert hasattr(node, attr), f"MockNode has no attribute {attr!r}"
        assert (
            fs_name,
            prop_name,
        ) in _NON_BOOT_VALUES, f"add a non-boot drive value for {fs_name}.{prop_name} to this test"


@pytest.mark.parametrize(("fs_name", "prop_name"), sorted(MockNode._VOLATILE_PROP_ATTRS))
@pytest.mark.asyncio
async def test_reboot_restores_volatile_prop_to_boot_value(fs_name: str, prop_name: str) -> None:
    """Table-driven over the registry: drive away from boot value, reboot, verify."""
    node = _make_node()
    attr = MockNode._VOLATILE_PROP_ATTRS[(fs_name, prop_name)]
    boot_value = _prop_boot_value(fs_name, prop_name)
    non_boot = _NON_BOOT_VALUES[(fs_name, prop_name)]
    assert non_boot != boot_value

    await node._process_desired_properties({fs_name: {prop_name: non_boot}})
    assert getattr(node, attr) == non_boot, "drive failed — the mock does not model this prop"

    node.reboot()
    assert getattr(node, attr) == boot_value


@pytest.mark.asyncio
async def test_nv_props_survive_reboot() -> None:
    """NV writable props model NVRAM: location, antenna select, commissioning."""
    node = _make_node()
    await node._process_desired_properties(
        {
            NODE_SET: {
                "lat": 401234567,
                "lon": -408765432,
                "elevation": 210000,
                "coprocAnt": 1,
                "commissioned": True,
            }
        }
    )

    node.reboot()

    assert node.lat == 401234567
    assert node.lon == -408765432
    assert node.elevation == 210000
    assert node.coproc_ant == 1
    # A device that reverted to not-commissioned on every power cycle would
    # silently drop out of service, so this is the property's whole point.
    assert node.commissioned is True


@pytest.mark.asyncio
async def test_reboot_resets_uptime_and_drops_pending_batsocset() -> None:
    node = _make_node()
    node._start_time = asyncio.get_running_loop().time() - 5000.0
    await node._process_desired_properties({"pwr": {"batSocSet": 80}})
    assert node._pending_bat_soc_set == 80

    node.reboot()

    assert node._pending_bat_soc_set is None
    uptime = asyncio.get_running_loop().time() - node._start_time
    assert uptime < 5.0, "node.uptime must restart from zero on power cycle"


@pytest.mark.asyncio
async def test_reboot_kills_a_latched_reboot_countdown_and_stays_online() -> None:
    """A power cycle NOW supersedes a scheduled one — and unlike
    cancel_pending_reboot, the node comes back (is online) afterwards."""
    node = _make_node()
    await node._process_desired_properties({NODE_SET: {"rebootTmo": 60}})
    assert node._reboot_task is not None

    node.reboot()
    await asyncio.sleep(0)  # let the cancellation delivery run

    assert node._reboot_task is None
    assert node._online is True, "reboot() must not trip the die-instead-of-reboot path"


@pytest.mark.asyncio
async def test_cancel_pending_reboot_still_kills_the_node() -> None:
    """The cancel_pending_reboot semantic must survive the reboot() detach:
    cancelling with the task still attached means the node never returns."""
    node = _make_node()
    await node._process_desired_properties({NODE_SET: {"rebootTmo": 60}})
    task = node._reboot_task
    assert task is not None
    await asyncio.sleep(0)  # let the countdown task enter its try block

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert node._online is False
