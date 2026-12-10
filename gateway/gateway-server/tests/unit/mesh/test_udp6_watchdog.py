# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests: UDP6 watchdog restarts only on kernel-reported listener death.

Registration recency is not a health signal. A trigger like "no
registration received in advertisement_interval * 5 seconds" has a premise
that is false on a healthy network: firmware registers once per
advertisement-hash (``net_mon.c``) and then stays silent, so a registered
fleet sends zero registrations in steady state. Such a trigger would be
permanently true and cycle the listener every debounce interval
indefinitely. These tests pin the contract: a quiet network never restarts the listener; only
``listener_dead`` does.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.shared.clock import epoch
from src.mesh.gateway import MeshGateway

pytestmark = pytest.mark.unit


def _gateway(*, listener_dead: bool, last_registration_age_sec: float | None) -> MeshGateway:
    udp_rpc = MagicMock()
    udp_rpc.listener_dead = listener_dead
    udp_rpc._last_registration_received_at = (
        None if last_registration_age_sec is None else epoch() - last_registration_age_sec
    )
    udp_rpc.restart_listener = AsyncMock()
    return MeshGateway(rpc=MagicMock(), udp_rpc=udp_rpc)


@pytest.mark.asyncio
async def test_quiet_network_with_healthy_listener_never_restarts():
    """Hours without a registration is the healthy steady state -- no restart.

    Guards against reintroducing registration recency as a health signal:
    the mocked ``udp_rpc`` carries a 19.6h-old ``_last_registration_received_at``,
    so any future staleness read would trip a restart and fail this test.
    """
    gw = _gateway(listener_dead=False, last_registration_age_sec=19.6 * 3600)

    out = await gw._udp6_watchdog_check_once(0.0)

    gw.udp_rpc.restart_listener.assert_not_awaited()
    assert out == 0.0


@pytest.mark.asyncio
async def test_kernel_reported_death_restarts_and_records_error():
    from src.infrastructure.errors.error_store import get_error_store, init_error_store

    init_error_store(capacity=10)
    gw = _gateway(listener_dead=True, last_registration_age_sec=5.0)

    out = await gw._udp6_watchdog_check_once(0.0)

    gw.udp_rpc.restart_listener.assert_awaited_once()
    assert out > 0.0  # debounce anchor advanced to the restart time

    store = get_error_store()
    assert store is not None
    recorded = [r for r in store.get_recent(limit=10) if r["error_code"] == "udp6_listener_restarted"]
    assert len(recorded) == 1
    assert recorded[0]["severity"] == "HIGH"
    assert recorded[0]["component"] == "mesh.udp6"


@pytest.mark.asyncio
async def test_restart_debounced_within_min_interval():
    """A listener still flagged dead right after a restart must not re-fire."""
    gw = _gateway(listener_dead=True, last_registration_age_sec=None)

    anchor = await gw._udp6_watchdog_check_once(0.0)
    out = await gw._udp6_watchdog_check_once(anchor)

    gw.udp_rpc.restart_listener.assert_awaited_once()
    assert out == anchor
