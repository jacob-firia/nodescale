# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The acknowledgement gate on the real poll path.

The acknowledgement protocol has the node hold onto changed properties until the gateway confirms
it decoded the report carrying them. That confirmation is a promise: the node
throws the retained copy away on our word, so acknowledging a report we did not
actually ingest loses those values permanently — the exact failure the feature
exists to prevent, reintroduced from the other side.

These tests drive ``MeshGateway.poll_node`` against a mocked RPC and pin when
the gateway does and does not make that promise, plus the strip-and-prune that
keeps the sequence itself from reading as device state.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.features_desc import NODE_SET
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration

# node feature key 1; reportSeq prop key 29; uptime prop key 4.
NODE_SET_KEY = 1
REPORT_SEQ_KEY = 34


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock(return_value={})

    async def _swt(uri, func, args, *, timeout, response_expected=True, probe=False, timing=None):
        return await asyncio.wait_for(
            rpc.send_rpc(uri, func, args, response_expected=response_expected),
            timeout=timeout,
        )

    rpc.send_rpc_with_timeout = AsyncMock(side_effect=_swt)
    return rpc


@pytest.fixture
def mock_udp_rpc() -> Any:
    udp_rpc = MagicMock()
    udp_rpc.register_handler = MagicMock()
    return udp_rpc


@pytest.fixture
def gateway(mock_rpc: Any, mock_udp_rpc: Any) -> MeshGateway:
    return MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "max_failed_polls": 3},
    )


@pytest.fixture
def node_twin() -> Any:
    mac = "AA:BB:CC:DD:EE:FF"
    sync_manager = CommandsManager().create_mesh_sync_manager(mac, MagicMock(status=ConnectionStatus.ONLINE))
    twin = TransportNodeProxy(mac, "coap://[fe80::1]:5683", sync_manager)
    twin.status = ConnectionStatus.ONLINE
    return twin


class _RecordingIngest:
    """A poll ingest port that records what it was handed, and raises when told to."""

    def __init__(self, *, ok: bool) -> None:
        self.seen: list[dict[str, Any]] = []
        self.ok = ok

    def ingest(self, twin: TransportNodeProxy, update_data: dict[str, Any], **_meta: Any) -> None:
        self.seen.append(update_data)
        if not self.ok:
            raise RuntimeError("ingestion blew up")


def _observed(gateway: MeshGateway, *, ingest_ok: bool = True) -> list[dict[str, Any]]:
    """Give the gateway an ingest port standing in for the devices context's.

    It records what it was handed. ``ingest_ok=False`` models an ingest that
    blew up partway through: it raises, which the transport logs and does not
    re-raise, so the only trace is the acknowledgement the poll withholds.
    """
    port = _RecordingIngest(ok=ingest_ok)
    gateway.set_poll_ingest(port)
    return port.seen


class TestReportSeqIsStrippedBeforeIngestion:
    """The sequence never reaches the twin, and neither does the husk."""

    @pytest.mark.asyncio
    async def test_seq_only_response_reaches_observers_as_empty(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """An idle poll is a no-data poll, not an update.

        The node still answers every poll (the sequence self-dirties so a lost
        report is noticed), so without the strip every idle poll would look
        like a state change for as long as the fleet is running.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        seen = _observed(gateway)

        await gateway.poll_node(node_twin)

        assert seen == [{}]
        assert not seen[0], "payload must be falsy — app.py gates all twin work on this"

    @pytest.mark.asyncio
    async def test_real_properties_still_arrive(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """The strip takes the sequence and nothing else."""
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5, 4: 1234}}
        seen = _observed(gateway)

        await gateway.poll_node(node_twin)

        assert len(seen) == 1
        assert "reportSeq" not in seen[0].get(NODE_SET, {})
        assert seen[0][NODE_SET]["uptime"] == 1234

    @pytest.mark.asyncio
    async def test_idle_poll_does_not_open_a_twin_verify_pass(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """The pruning is what stops the Twin Wins escalation.

        This is the reason popping the key is not enough on its own. app.py gates its twin work on the
        per-poll payload being truthy, but then runs that work against the
        *accumulated* node state — so a leftover ``{"node": {}}`` husk is
        truthy enough to open a full verify pass against real values on every
        single idle poll, ticking ``awaiting_verify_count`` toward the drift
        escalation for a property nobody wrote.

        The two payloads below are the before and after of the prune, run
        through the same guard app.py uses.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        seen = _observed(gateway)

        await gateway.poll_node(node_twin)

        pruned = seen[0]
        husk = {NODE_SET: {}}  # what a bare pop would have produced

        # app.py: `raw_data = update_data or None` ... `if raw_data:`
        assert (pruned or None) is None, "pruned payload must not trigger the twin pass"
        assert (husk or None) is not None, (
            "the husk is truthy — this is why the empty map has to be pruned, " "not merely emptied"
        )


class TestAckGate:
    """The promise is only made when the report actually landed."""

    @pytest.mark.asyncio
    async def test_ack_advances_on_a_clean_ingested_response(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        _observed(gateway)

        assert node_twin.last_decoded_seq is None  # a fresh process has decoded nothing
        await gateway.poll_node(node_twin)
        assert node_twin.last_decoded_seq == 5

    @pytest.mark.asyncio
    async def test_ack_is_echoed_on_the_next_poll(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """The round trip: what we decoded last time rides the next request."""
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        _observed(gateway)

        await gateway.poll_node(node_twin)
        first_args = mock_rpc.send_rpc.await_args_list[0].args[2]
        assert first_args[2] is None, "nothing decoded yet on the first poll"

        await gateway.poll_node(node_twin)
        second_args = mock_rpc.send_rpc.await_args_list[1].args[2]
        assert second_args[2] == 5

    @pytest.mark.asyncio
    async def test_ingestion_failure_does_not_ack(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """The case the ack gate exists for.

        Acking this poll would let the node discard changes that never got
        stored.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        _observed(gateway, ingest_ok=False)

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq is None

    @pytest.mark.asyncio
    async def test_non_dict_response_does_not_ack(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """Parse failure — nothing was decoded, so there is nothing to confirm."""
        mock_rpc.send_rpc.return_value = "not a cbor map"
        _observed(gateway)

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq is None

    @pytest.mark.asyncio
    async def test_response_without_seq_does_not_ack(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """Firmware without acknowledgement: nothing to acknowledge, and nothing breaks."""
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {4: 1234}}
        _observed(gateway)

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq is None

    @pytest.mark.asyncio
    async def test_unknown_property_keys_still_ack(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """A key we cannot decode is not a delivery failure.

        The tolerant decoder skips keys it does not know and reports them on a
        side channel; everything else in the response still lands. Withholding
        the ack here would be asking the node to re-send a key it will keep
        sending and we will keep skipping — a livelock, and one that would hit
        exactly the mixed-version fleets this feature is meant to survive.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5, 250: 99}}
        _observed(gateway)

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq == 5

    @pytest.mark.asyncio
    async def test_a_stale_ack_is_not_re_advanced_after_a_failure(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """A failed poll leaves the previous acknowledgement standing.

        The gateway keeps confirming the last report it really has. The node
        sees an ack that no longer matches its current sequence, holds its
        retained changes, and re-sends — which is the whole mechanism working.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        _observed(gateway)
        await gateway.poll_node(node_twin)
        assert node_twin.last_decoded_seq == 5

        # Next report fails to ingest: the ack stays at 5, not 6, not None.
        _observed(gateway, ingest_ok=False)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 6}}
        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq == 5


class TestAckSupportedLatch:
    """The ack-supported latch is informational only. It must never change what we send."""

    @pytest.mark.asyncio
    async def test_latches_false_on_a_clean_response_without_seq(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {4: 1234}}
        _observed(gateway)

        await gateway.poll_node(node_twin)

        assert node_twin.ack_supported is False

    @pytest.mark.asyncio
    async def test_relatches_true_when_a_seq_reappears(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """A node upgraded in place starts carrying a sequence again."""
        _observed(gateway)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {4: 1234}}
        await gateway.poll_node(node_twin)
        assert node_twin.ack_supported is False

        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        await gateway.poll_node(node_twin)
        assert node_twin.ack_supported is True

    @pytest.mark.asyncio
    async def test_args_stay_three_element_for_an_unsupported_node(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """The latch is diagnostics, not a protocol switch.

        Shrinking the args for a node that looks old would make the shape
        depend on history, and there is no way to learn a node is new again
        without sending the third element anyway.
        """
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {4: 1234}}
        _observed(gateway)

        await gateway.poll_node(node_twin)
        assert node_twin.ack_supported is False

        await gateway.poll_node(node_twin)
        assert len(mock_rpc.send_rpc.await_args_list[1].args[2]) == 3


class TestAckProgressCounters:
    """The gateway-observable half of "is this node's loop healthy?".

    The node-side question — how long has its retention mask been non-empty —
    is not observable from here at all. These counters answer the version of it
    the gateway can actually see, and the ``twin`` diag row reads them.
    """

    @pytest.mark.asyncio
    async def test_advancing_ack_resets_the_counter_and_stamps_the_time(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        _observed(gateway)
        node_twin.polls_since_ack_advanced = 9

        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        await gateway.poll_node(node_twin)

        assert node_twin.polls_since_ack_advanced == 0
        assert node_twin.last_ack_advanced_at is not None

    @pytest.mark.asyncio
    async def test_a_repeated_sequence_counts_as_no_progress(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """The same sequence twice means the node is re-sending, not advancing.

        Real firmware self-dirties its sequence on every response, so a repeat
        means the gateway is seeing the same report again — which is exactly
        the "not landing" case the counter exists to surface.
        """
        _observed(gateway)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}

        await gateway.poll_node(node_twin)
        assert node_twin.polls_since_ack_advanced == 0
        await gateway.poll_node(node_twin)
        await gateway.poll_node(node_twin)

        assert node_twin.polls_since_ack_advanced == 2

    @pytest.mark.asyncio
    async def test_a_withheld_ack_counts_as_no_progress(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """A failed ingest does not advance the ack, so it must not look like
        progress either — otherwise the counter would read healthy on exactly
        the nodes whose data is being dropped."""
        _observed(gateway, ingest_ok=False)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq is None
        assert node_twin.polls_since_ack_advanced == 1

    @pytest.mark.asyncio
    async def test_first_contact_is_distinguished_from_a_requested_baseline(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """Only two reasons exist, and both are gateway-initiated by design."""
        _observed(gateway)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}

        await gateway.poll_node(node_twin, full_get=True)
        assert node_twin.last_full_read_reason == "first_contact"
        assert node_twin.last_full_read_at is not None

        await gateway.poll_node(node_twin, full_get=True)
        assert node_twin.last_full_read_reason == "gateway_requested"

    @pytest.mark.asyncio
    async def test_a_plain_get_never_stamps_a_full_read(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """Even when the response is full-shaped. The node-side causes of an
        unsolicited full report are not inferable here, so recording one would
        put a wrong reason in front of whoever is triaging."""
        _observed(gateway)
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5, 4: 100}, 3: {2: 1}}

        await gateway.poll_node(node_twin)

        assert node_twin.last_full_read_at is None
        assert node_twin.last_full_read_reason is None


class TestIngestPort:
    """The gateway acks only after the ingest port returns, and tells the observers after it."""

    @pytest.mark.asyncio
    async def test_no_ingest_port_means_no_ack(self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any) -> None:
        """Nothing ingested the report, so nothing may confirm it."""
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq is None
        assert node_twin.last_ingested_at is None

    @pytest.mark.asyncio
    async def test_a_raising_observer_does_not_withhold_the_ack(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """Observers are told, never asked: the ingest port alone decides the ack."""
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        _observed(gateway)
        gateway.register_update_callback(MagicMock(side_effect=RuntimeError("observer blew up")))

        await gateway.poll_node(node_twin)

        assert node_twin.last_decoded_seq == 5

    @pytest.mark.asyncio
    async def test_observers_hear_of_the_poll_after_it_is_ingested(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5, 4: 1234}}
        order: list[str] = []
        port = MagicMock()
        port.ingest.side_effect = lambda *_a, **_k: order.append("ingest")
        gateway.set_poll_ingest(port)
        gateway.register_update_callback(lambda twin, data: order.append("observer"))

        await gateway.poll_node(node_twin)

        assert order == ["ingest", "observer"]

    @pytest.mark.asyncio
    async def test_the_poll_says_whether_it_was_a_full_read(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5}}
        port = MagicMock()
        gateway.set_poll_ingest(port)

        await gateway.poll_node(node_twin, full_get=True)
        await gateway.poll_node(node_twin)

        assert [c.kwargs["full"] for c in port.ingest.call_args_list] == [True, False]
        assert all(c.kwargs["forced_targets"] is None for c in port.ingest.call_args_list)

    @pytest.mark.asyncio
    async def test_a_missed_poll_is_ingested_with_no_data(
        self, gateway: MeshGateway, node_twin: Any, mock_rpc: Any
    ) -> None:
        """A missed poll still moves the device's connectivity, so it reaches the port too."""
        mock_rpc.send_rpc.side_effect = TimeoutError()
        port = MagicMock()
        gateway.set_poll_ingest(port)

        await gateway.poll_node(node_twin)

        port.ingest.assert_called_once()
        assert port.ingest.call_args.args[1] == {}

    @pytest.mark.asyncio
    async def test_a_forced_read_names_its_targets_to_the_port(
        self, mock_rpc: Any, mock_udp_rpc: Any, node_twin: Any
    ) -> None:
        from src.core.devices.use_cases.on_demand_read_queue import OnDemandReadQueue

        gateway = MeshGateway(rpc=mock_rpc, udp_rpc=mock_udp_rpc, on_demand_read_queue=OnDemandReadQueue())
        mock_rpc.send_rpc.return_value = {NODE_SET_KEY: {REPORT_SEQ_KEY: 5, 4: 1234}}
        port = MagicMock()
        gateway.set_poll_ingest(port)

        await gateway.poll_node(node_twin, targets={NODE_SET: ["uptime"]})

        meta = port.ingest.call_args.kwargs
        assert meta["forced_targets"] == {NODE_SET: ["uptime"]}
        assert meta["forced_latency_ms"] >= 0.0
