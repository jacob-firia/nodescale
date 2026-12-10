# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``PollIngest``: the devices context's side of the poll ingest port."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.use_cases.poll_ingest import PollIngest
from src.infrastructure.store import NodeConfig, Store
from src.mesh.features_desc import NODE_SET
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:FF"


def _twin() -> TransportNodeProxy:
    return TransportNodeProxy(MAC, "coap://[fd12::1]:5683", MagicMock())


def _store() -> Store:
    store = Store()
    store.register(NodeConfig)
    return store


def _ingest(*, handlers: list[Any] | None = None, registry: Any = None, rows: tuple[Any, ...] = ()) -> PollIngest:
    return PollIngest(store=_store(), handlers=handlers or [], device_registry=registry, polled_rows=rows)


def test_the_chain_sees_the_poll_with_its_meta() -> None:
    seen: list[Any] = []
    ingest = _ingest(handlers=[lambda _store, result: seen.append(result)])

    ingest.ingest(
        _twin(),
        {NODE_SET: {"uptime": 5}},
        full=True,
        forced_targets={NODE_SET: ["uptime"]},
        forced_latency_ms=12.5,
    )

    (result,) = seen
    assert (result.device_id, result.success, result.is_full) == (MAC, True, True)
    assert result.raw_data == {NODE_SET: {"uptime": 5}}
    assert (result.forced_targets, result.forced_latency_ms) == ({NODE_SET: ["uptime"]}, 12.5)


def test_an_empty_poll_is_a_no_data_result() -> None:
    seen: list[Any] = []
    ingest = _ingest(handlers=[lambda _store, result: seen.append(result)])

    ingest.ingest(_twin(), {}, full=False)

    (result,) = seen
    assert (result.success, result.raw_data, result.reason) == (False, None, "no_data")


def test_an_empty_poll_never_creates_a_device() -> None:
    """Silence from a deleted device must not re-add it."""
    registry = MagicMock()
    registry.get_node.return_value = None

    _ingest(registry=registry).ingest(_twin(), {}, full=False)

    registry.ingest.assert_not_called()


def test_an_empty_poll_still_moves_a_known_devices_connectivity() -> None:
    registry = MagicMock()

    _ingest(registry=registry).ingest(_twin(), {}, full=False)

    registry.ingest.assert_called_once()
    assert registry.ingest.call_args.args == (MAC, None)


def test_a_poll_with_data_checks_the_writes_against_the_merged_state() -> None:
    registry = MagicMock()
    registry.get_node.return_value.get_all_feature_data.return_value = {NODE_SET: {"uptime": 5}}
    twin = _twin()
    twin.apply_reported_state = MagicMock()

    _ingest(registry=registry).ingest(twin, {NODE_SET: {"uptime": 5}}, full=False)

    twin.apply_reported_state.assert_called_once()
    assert twin.apply_reported_state.call_args.args[0] == {NODE_SET: {"uptime": 5}}


def test_the_polled_rows_are_marked_before_the_chain_and_rebuilt_after() -> None:
    order: list[str] = []
    rows = MagicMock()
    rows.mark_dirty.side_effect = lambda mac: order.append("dirty")
    rows.refresh.side_effect = lambda mac: order.append("refresh")

    _ingest(handlers=[lambda _store, _result: order.append("chain")], rows=(rows,)).ingest(_twin(), {}, full=False)

    assert order == ["dirty", "chain", "refresh"]


def test_a_failing_registry_raises_so_the_transport_withholds_the_ack() -> None:
    registry = MagicMock()
    registry.ingest.side_effect = RuntimeError("store down")

    with pytest.raises(RuntimeError):
        _ingest(registry=registry).ingest(_twin(), {NODE_SET: {"uptime": 5}}, full=False)
