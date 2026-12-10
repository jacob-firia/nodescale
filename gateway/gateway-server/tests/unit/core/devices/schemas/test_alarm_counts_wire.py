# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The per-node alarm counts survive the core-to-wire hop intact.

The ack-all and clear-rtn routers build their wire response by dumping the
core `NodeAlarmCountsBreakdown` into the wire `AlarmCounts` model.
Pydantic ignores unknown keys, so a field present in the core model but
absent from the wire model is not an error anywhere -- it is silently
dropped on the floor. That is how `annunciated` vanished once already, at
the frontend Zod boundary; this pins the server-side boundary.
"""

from __future__ import annotations

import pytest

from src.core.alarms.use_cases.schemas.ack_responses import NodeAlarmCountsBreakdown
from src.core.devices.schemas.responses import NodeAcknowledgeAllResponse, NodeClearRTNResponse

pytestmark = pytest.mark.unit


def _breakdown() -> NodeAlarmCountsBreakdown:
    # The shape that made one `total` ambiguous: recovered-unacked alarms
    # only. On record: 2. Demanding attention: 0.
    return NodeAlarmCountsBreakdown(rtn=2, total=2, annunciated=0)


def test_clear_rtn_wire_response_carries_every_count() -> None:
    resp = NodeClearRTNResponse(
        cleared_count=0,
        node_id="node-1",
        new_status="normal",
        alarm_counts=_breakdown().model_dump(),
    )
    wire = resp.model_dump(by_alias=True)["alarmCounts"]
    assert wire["total"] == 2
    assert wire["annunciated"] == 0
    assert wire["rtn"] == 2


def test_acknowledge_all_wire_response_carries_every_count() -> None:
    resp = NodeAcknowledgeAllResponse(
        acknowledged_count=0,
        node_id="node-1",
        new_status="normal",
        alarm_counts=_breakdown().model_dump(),
    )
    wire = resp.model_dump(by_alias=True)["alarmCounts"]
    assert wire["total"] == 2
    assert wire["annunciated"] == 0
