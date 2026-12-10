# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway reads each radio's RCP status from the RCP manager it is given.

The composition root hands it every radio with the manager of the border
router that radio runs, or none for a radio that is off. Each radio's
``mesh.rcp.<radio>`` health row describes that radio, and so does that
radio's mesh status; nothing reads the radios as one. A row reads what the
last probe found (``refresh_probes``).
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from src.core.gateway.use_cases.services.gateway_service import Gateway
from src.core.shared.health import DOWN, OK, UNKNOWN

pytestmark = pytest.mark.unit


def _rcp(status: str) -> MagicMock:
    return MagicMock(**{"get_status.return_value": status})


async def _gateway(**rcp_managers: MagicMock | None) -> Gateway:
    gateway = Gateway(start_time=datetime.now(UTC), rcp_managers=rcp_managers)
    await gateway.refresh_probes()
    return gateway


async def test_rcp_health_reads_the_injected_manager() -> None:
    rcp = _rcp("active")
    gateway = await _gateway(subghz=rcp)
    assert gateway.rcp_health("subghz") == (OK, None)
    rcp.get_status.assert_called_once()


async def test_an_inactive_radio_is_down() -> None:
    gateway = await _gateway(subghz=_rcp("inactive"))
    assert gateway.rcp_health("subghz") == (DOWN, "service_inactive")


async def test_a_radio_that_is_off_is_no_bad_news() -> None:
    gateway = await _gateway(subghz=_rcp("active"), **{"2p4ghz": None})
    assert gateway.radios == ["subghz", "2p4ghz"]
    assert gateway.rcp_health("2p4ghz") == (UNKNOWN, "radio_off")


async def test_each_radio_reads_its_own_manager() -> None:
    subghz, thread = _rcp("active"), _rcp("inactive")
    gateway = await _gateway(subghz=subghz, **{"2p4ghz": thread})
    assert gateway.rcp_health("subghz") == (OK, None)
    assert gateway.rcp_health("2p4ghz") == (DOWN, "service_inactive")


async def test_the_network_status_has_no_whole_gateway_rcp_row() -> None:
    gateway = await _gateway(subghz=_rcp("active"), **{"2p4ghz": _rcp("inactive")})
    assert "rcp" not in gateway.get_status(mesh_online=True)["network_status"]


def test_a_radio_not_yet_probed_is_unavailable() -> None:
    gateway = Gateway(start_time=datetime.now(UTC), rcp_managers={"subghz": _rcp("active")})
    assert gateway.rcp_health("subghz") == (UNKNOWN, "probe_unavailable")
