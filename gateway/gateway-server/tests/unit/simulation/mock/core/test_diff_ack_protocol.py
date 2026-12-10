# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""MockNet parity for the diff acknowledgement protocol.

The e2e tier drives mock nodes, not real firmware, so any property of the
protocol the e2e tier asserts is only as trustworthy as this parity. These
tests pin the mock against the behaviour of the node's C:

- every ``get`` response carries ``node.reportSeq``, and it changes each time;
- content stays retained until the gateway echoes the matching sequence back;
- a mismatched, absent, or malformed ack releases nothing;
- ``fget`` never acknowledges, because the firmware's fget path never reads the
  ack slot (it passes a null target mask, which gates both trailing elements).

The core runs no SIL tier of its own; where a product's SIL tests assert a
claim here against real firmware, that test is the authority and this is the
parity check.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest

_project_root = str(Path(__file__).parent.parent.parent.parent)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from src.mesh.features_desc import NODE_SET
from src.simulation.mock.core.base_node import (  # noqa: E402
    DifferentialSnapshot,
    MockNode,
)

# features_desc.py: node = 1, reportSeq = 29, ledA1 = 1.
NODE_SET_KEY = 1
REPORT_SEQ_KEY = 34


def _make_node() -> MockNode:
    """A MockNode with mocked RPC."""
    mock_rpc = Mock()
    mock_rpc.register_handler = Mock()
    mock_udp = Mock()
    mock_udp.register_handler = Mock()
    with patch.object(MockNode, "_load_default_alarm_configs"):
        return MockNode("ack-test", mock_rpc, mock_udp)


def _seq(response: dict[int, Any] | None) -> int | None:
    """Pull ``node.reportSeq`` out of an int-keyed response, or None."""
    if not isinstance(response, dict):
        return None
    node_props = response.get(NODE_SET_KEY)
    if not isinstance(node_props, dict):
        return None
    value = node_props.get(REPORT_SEQ_KEY)
    return value if isinstance(value, int) else None


@pytest.mark.unit
class TestSnapshotRetention:
    """DifferentialSnapshot's ack layer, driven directly."""

    def test_seq_stamped_into_every_response(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=True)
        first = snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert first[NODE_SET]["reportSeq"] == 1

        # Identical data — nothing changed, but the response still carries a
        # fresh sequence. That is what makes a lost response detectable: the
        # node is dirty by construction rather than silently idle.
        second = snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert second[NODE_SET]["reportSeq"] == 2

    def test_unacked_content_rides_every_response(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})

        # No ack, and ledA1 has not changed again — without retention this diff
        # would omit it, and the gateway would never see the value.
        again = snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})
        assert again[NODE_SET]["ledA1"] is True

    def test_matching_ack_releases_the_mask(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})

        assert snap.acknowledge(snap.report_seq) is True
        assert snap.unacked == {}

        after = snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})
        # Only the self-dirtying sequence remains.
        assert after == {NODE_SET: {"reportSeq": snap.report_seq}}

    def test_stale_ack_releases_nothing(self) -> None:
        """An ack for an older response means something in between was lost."""
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"ledA1": True}})
        stale = snap.report_seq
        snap.compute_differential({NODE_SET: {"ledA1": True}})

        assert snap.acknowledge(stale) is False
        assert "ledA1" in snap.unacked[NODE_SET]

    def test_null_ack_releases_nothing(self) -> None:
        """None is the gateway's 'nothing decoded yet' sentinel, not a match."""
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert snap.acknowledge(None) is False
        assert "ledA1" in snap.unacked[NODE_SET]

    def test_seq_wraps_at_16_bits(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=True)
        snap._report_seq = 0xFFFF
        result = snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert result[NODE_SET]["reportSeq"] == 0
        # 0 is a live sequence after a wrap, which is exactly why the gateway
        # sends CBOR null — not 0 — for "nothing decoded yet".
        assert snap.acknowledge(0) is True

    def test_retained_property_re_reports_with_its_current_value(self) -> None:
        """Retention re-sends the live value, not the value first emitted.

        Mirrors firmware, which re-encodes from the live property table when a
        retained bit is folded in. A deadband-suppressed drift therefore rides
        along: the property is outstanding, so its fresh value goes out.
        """
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"sysTmp": 25.0}})

        # 0.2 is inside sysTmp's 1.0 deadband, so change detection alone would
        # suppress it — but sysTmp is unacknowledged, so it re-reports at 25.2.
        drifted = snap.compute_differential({NODE_SET: {"sysTmp": 25.2}})
        assert drifted[NODE_SET]["sysTmp"] == pytest.approx(25.2)

    def test_deadband_resumes_once_acknowledged(self) -> None:
        """The retention mask suspends deadband suppression; it does not defeat it."""
        snap = DifferentialSnapshot(ack_protocol=True)
        snap.compute_differential({NODE_SET: {"sysTmp": 25.0}})
        snap.acknowledge(snap.report_seq)

        quiet = snap.compute_differential({NODE_SET: {"sysTmp": 25.2}})
        assert "sysTmp" not in quiet[NODE_SET]


@pytest.mark.unit
class TestSnapshotWithoutAckProtocol:
    """ack_protocol=False is the plain diff engine: no sequence, so an unacked diff is not resent."""

    def test_no_seq_stamped(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=False)
        result = snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert "reportSeq" not in result[NODE_SET]

    def test_content_is_lost_when_unacknowledged(self) -> None:
        """This assertion pins the loss, not a desirable behaviour."""
        snap = DifferentialSnapshot(ack_protocol=False)
        snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})
        again = snap.compute_differential({NODE_SET: {"ledA1": True, "uptime": 100}})
        assert again == {}

    def test_acknowledge_is_inert(self) -> None:
        snap = DifferentialSnapshot(ack_protocol=False)
        snap.compute_differential({NODE_SET: {"ledA1": True}})
        assert snap.acknowledge(snap.report_seq) is False


@pytest.mark.unit
@pytest.mark.asyncio
class TestNodeVerbRouting:
    """Which verbs consume the ack, driven through the node's real handlers."""

    async def test_get_response_carries_a_sequence(self) -> None:
        node = _make_node()
        response = await node._handle_get_verb(None, [{}, {}, None])
        assert _seq(response) is not None

    async def test_get_consumes_the_ack(self) -> None:
        """An acked property drops out of the mask; the mask itself refills.

        Asserting the mask is *empty* after an ack would be wrong: the ack is
        consumed before the response is computed, and whatever that response
        carries is immediately outstanding again. Several of this node's
        properties drift every poll (RSSI, temperature, battery), so the mask
        is never empty in practice. ``ledA1`` is stable, so it can only be in
        the mask by retention — which makes it the discriminating probe.
        """
        node = _make_node()
        await node._handle_get_verb(None, [{}, {}, None])
        seq = node._diff_snapshot.report_seq
        assert "ledA1" in node._diff_snapshot.unacked[NODE_SET], "boot report should arm ledA1"

        await node._handle_get_verb(None, [{}, {}, seq])
        assert "ledA1" not in node._diff_snapshot.unacked.get(NODE_SET, set())

    async def test_get_with_stale_ack_keeps_the_mask(self) -> None:
        node = _make_node()
        await node._handle_get_verb(None, [{}, {}, None])
        await node._handle_get_verb(None, [{}, {}, 0xBEEF])
        assert node._diff_snapshot.unacked != {}

    async def test_short_args_do_not_acknowledge(self) -> None:
        """Older gateways send fewer than three elements; nothing is released."""
        node = _make_node()
        await node._handle_get_verb(None, [])
        await node._handle_get_verb(None, [{}, {}])
        assert node._diff_snapshot.unacked != {}

    async def test_boolean_in_the_ack_slot_is_not_a_sequence(self) -> None:
        node = _make_node()
        await node._handle_get_verb(None, [{}, {}, None])
        # bool subclasses int, so an unguarded isinstance check would read
        # True as sequence 1 and could release the mask by accident.
        node._diff_snapshot._report_seq = 1
        await node._handle_get_verb(None, [{}, {}, True])
        assert node._diff_snapshot.unacked != {}

    async def test_fget_never_acknowledges(self) -> None:
        """Parity with firmware: fget's null target mask gates the ack slot off."""
        node = _make_node()
        await node._handle_get_verb(None, [{}, {}, None])
        seq = node._diff_snapshot.report_seq

        await node.handle_fget(None, [{}, {}, seq])
        assert node._diff_snapshot.unacked != {}, "fget acknowledged; real firmware would still be holding the mask"
