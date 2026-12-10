# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Integration tests: gateway.py poll_node → FgetPayloadMonitor data path.

Verifies that MeshGateway.poll_node correctly calls
FgetPayloadMonitor.on_payload_decoded with the approximated CBOR
payload size (via cbor2.dumps), and that the monitor emits the
expected ErrorStore records at the 80% and 95% thresholds.

These tests use a minimal MeshGateway fixture with a mocked CoAP RPC
that returns dicts of controlled CBOR-encoded byte size.  No Docker,
no Wi-SUN hardware, and no full E2EHarness boot required.
"""

from __future__ import annotations

import asyncio
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import cbor2
import pytest

from src.core.devices.use_cases.property_sync_manager import CommandsManager
from src.core.devices.use_cases.services.fget_payload_monitor import (
    ALERT_THRESHOLD_BYTES,
    WARN_THRESHOLD_BYTES,
    FgetPayloadMonitor,
)
from src.infrastructure.errors.error_store import ErrorStore
from src.mesh.feature_data import ConnectionStatus
from src.mesh.gateway import MeshGateway
from src.mesh.node_proxy import TransportNodeProxy

pytestmark = pytest.mark.integration

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_cbor_dict_of_approx_bytes(target_bytes: int) -> dict:
    """Build a CBOR-encodable dict whose cbor2.dumps() size ≈ target_bytes.

    Uses a single large string value padded to reach the target.  The
    approach is iterative: start with an empty string and extend until the
    encoded size exceeds the target.
    """
    # Feature-set key 1 (node), property key 1 (ledA1) — any valid ints work.
    # We just need a dict whose CBOR encoding is large enough.
    padding = ""
    while True:
        candidate = {1: {1: padding}}
        if len(cbor2.dumps(candidate)) >= target_bytes:
            return candidate
        # Grow by ~50 bytes at a time
        padding += "X" * 50


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_rpc() -> Any:
    rpc = MagicMock()
    rpc.send_rpc = AsyncMock()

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
def gateway_with_monitor(mock_rpc: Any, mock_udp_rpc: Any):
    """MeshGateway with an injected FgetPayloadMonitor and mock ErrorStore."""
    gw = MeshGateway(
        rpc=mock_rpc,
        udp_rpc=mock_udp_rpc,
        mesh_config={"rpc_timeout": 1.0, "max_failed_polls": 3},
    )
    mock_error_store = MagicMock(spec=ErrorStore)
    monitor = FgetPayloadMonitor(error_store=mock_error_store)
    gw._fget_payload_monitor = monitor  # type: ignore[attr-defined]
    return gw, monitor, mock_error_store, mock_rpc


@pytest.fixture
def node_twin() -> Any:
    mac = "AA:BB:CC:DD:EE:FF"
    commands_manager = CommandsManager()
    placeholder = MagicMock()
    placeholder.status = ConnectionStatus.ONLINE
    sync_manager = commands_manager.create_mesh_sync_manager(mac, placeholder)
    twin = TransportNodeProxy(
        node_mac=mac,
        node_uri="coap://[fe80::1]:5683",
        sync_manager=sync_manager,
    )
    twin.status = ConnectionStatus.ONLINE
    return twin


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_small_payload_does_not_trigger_error_store(gateway_with_monitor, node_twin) -> None:
    """Payload < 819 B (below 80% threshold) → error_store.record NOT called."""
    gw, _, mock_error_store, mock_rpc = gateway_with_monitor

    # Build a dict whose cbor2.dumps() size is below WARN_THRESHOLD_BYTES.
    small_payload = {1: {1: "tiny"}}
    assert (
        len(cbor2.dumps(small_payload)) < WARN_THRESHOLD_BYTES
    ), "Test fixture assumption violated: small_payload is too large"

    mock_rpc.send_rpc.return_value = small_payload
    await gw.poll_node(node_twin)

    mock_error_store.record.assert_not_called()


@pytest.mark.asyncio
async def test_payload_above_warn_threshold_emits_low_severity(gateway_with_monitor, node_twin) -> None:
    """Payload >= 819 B (≥80%) → error_store.record called with LOW severity."""
    gw, _, mock_error_store, mock_rpc = gateway_with_monitor

    # Build a dict whose cbor2.dumps() size is just above WARN_THRESHOLD_BYTES.
    large_payload = _make_cbor_dict_of_approx_bytes(WARN_THRESHOLD_BYTES + 10)
    encoded_size = len(cbor2.dumps(large_payload))
    assert encoded_size >= WARN_THRESHOLD_BYTES, (
        f"Test fixture assumption violated: payload is only {encoded_size}B " f"(need >= {WARN_THRESHOLD_BYTES}B)"
    )
    assert encoded_size < ALERT_THRESHOLD_BYTES, "Test fixture should be below alert threshold for this test case"

    mock_rpc.send_rpc.return_value = large_payload
    await gw.poll_node(node_twin)

    mock_error_store.record.assert_called_once()
    rec = mock_error_store.record.call_args[0][0]
    from src.core.observability.severity import Severity

    assert rec.severity == Severity.LOW
    assert rec.error_code == "fget_payload_growing"


@pytest.mark.asyncio
async def test_payload_above_alert_threshold_emits_medium_severity(gateway_with_monitor, node_twin) -> None:
    """Payload >= 972 B (≥95%) → error_store.record called with MEDIUM severity."""
    gw, _, mock_error_store, mock_rpc = gateway_with_monitor

    # Build a dict whose cbor2.dumps() size is above ALERT_THRESHOLD_BYTES.
    near_limit_payload = _make_cbor_dict_of_approx_bytes(ALERT_THRESHOLD_BYTES + 10)
    encoded_size = len(cbor2.dumps(near_limit_payload))
    assert encoded_size >= ALERT_THRESHOLD_BYTES, (
        f"Test fixture assumption violated: payload is only {encoded_size}B " f"(need >= {ALERT_THRESHOLD_BYTES}B)"
    )

    mock_rpc.send_rpc.return_value = near_limit_payload
    await gw.poll_node(node_twin)

    mock_error_store.record.assert_called_once()
    rec = mock_error_store.record.call_args[0][0]
    from src.core.observability.severity import Severity

    assert rec.severity == Severity.MEDIUM
    assert rec.error_code == "fget_payload_near_limit"
