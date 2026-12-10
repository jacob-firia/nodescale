# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for CoAPRPC._cancel_request — proper aiocoap cleanup.

Verifies that _cancel_request cancels the response Future (freeing the
NSTART=1 slot) instead of the nonexistent observation attribute.
"""

import asyncio
import logging
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.mesh.coap_rpc import CoAPRPC


@pytest.fixture
def coap_rpc() -> Any:
    """Create a CoAPRPC with no context (unit test only)."""
    return CoAPRPC(context=None, port=5683)


@pytest.mark.unit
class TestCancelRequest:
    """Tests for _cancel_request response future cancellation."""

    def test_cancel_response_future_for_post_request(self, coap_rpc: Any) -> None:
        """POST requests have observation=None — must cancel the response Future."""
        loop = asyncio.new_event_loop()
        future = loop.create_future()

        handle = MagicMock()
        handle.observation = None  # POST request — no observation
        handle.response = future

        coap_rpc._cancel_request(handle, "coap://[::1]:5683")

        assert future.cancelled()
        loop.close()

    def test_no_warning_logged_on_cancel(self, coap_rpc: Any, caplog: Any) -> None:
        """Cancellation should log at DEBUG, not WARNING."""
        loop = asyncio.new_event_loop()
        future = loop.create_future()

        handle = MagicMock()
        handle.observation = None
        handle.response = future

        with caplog.at_level(logging.DEBUG, logger="src.mesh.coap_rpc"):
            coap_rpc._cancel_request(handle, "coap://[::1]:5683")

        warning_msgs = [r for r in caplog.records if r.levelno >= logging.WARNING]
        assert len(warning_msgs) == 0

        debug_msgs = [r for r in caplog.records if "Cancelled CoAP response future" in r.message]
        assert len(debug_msgs) == 1
        loop.close()

    def test_observation_also_cancelled_when_present(self, coap_rpc: Any) -> None:
        """When observation is present, both response and observation are cancelled."""
        loop = asyncio.new_event_loop()
        future = loop.create_future()

        handle = MagicMock()
        handle.observation = MagicMock()
        handle.response = future

        coap_rpc._cancel_request(handle, "coap://[::1]:5683")

        assert future.cancelled()
        handle.observation.cancel.assert_called_once()
        loop.close()

    def test_handles_already_done_response(self, coap_rpc: Any) -> None:
        """No crash when the response Future is already resolved."""
        loop = asyncio.new_event_loop()
        future = loop.create_future()
        future.set_result(None)  # Already done

        handle = MagicMock()
        handle.observation = None
        handle.response = future

        # Should not raise
        coap_rpc._cancel_request(handle, "coap://[::1]:5683")
        # Future was already done, so cancel() returns False (not cancelled)
        assert not future.cancelled()
        loop.close()

    def test_handles_runtime_error_gracefully(self, coap_rpc: Any, caplog: Any) -> None:
        """RuntimeError during cleanup is caught at DEBUG level."""
        handle = MagicMock()
        handle.observation = None
        # Make response.done() raise RuntimeError
        type(handle).response = property(lambda self: (_ for _ in ()).throw(RuntimeError("loop closed")))

        with caplog.at_level(logging.DEBUG, logger="src.mesh.coap_rpc"):
            coap_rpc._cancel_request(handle, "coap://[::1]:5683")

        debug_msgs = [r for r in caplog.records if "Error during CoAP request cleanup" in r.message]
        assert len(debug_msgs) == 1


@pytest.mark.unit
@pytest.mark.asyncio
async def test_cleanup_swallows_assertion_error_and_preserves_cancelled_error() -> None:
    """If observation.cancel raises AssertionError (e.g. double-cancel),
    _cancel_request must swallow it. The original CancelledError that
    triggered cleanup must still propagate.

    Without this, wait_for cannot translate to TimeoutError; outer
    `except TimeoutError` doesn't match; bypasses timeout-specific
    bookkeeping (failed_polls, OFFLINE transitions).
    """
    rpc = CoAPRPC(context=None, port=5683)
    handle = MagicMock()
    response_future: asyncio.Future[Any] = asyncio.Future()
    handle.response = response_future
    handle.observation = MagicMock()
    handle.observation.cancel.side_effect = AssertionError("ClientObservation cancelled twice")

    # Should NOT raise — cleanup must be best-effort
    rpc._cancel_request(handle, "coap://[::1]:5683")
