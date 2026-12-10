# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.mesh._aiocoap_patches.

All tests in this module are unit-level: no real sockets, no real aiocoap
contexts. The import of RecvmsgSelectorDatagramTransport succeeds even on
macOS because we're only testing the patching logic, not the kernel behaviour.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


class TestApplyIdempotency:
    """apply() must be safe to call multiple times."""

    def setup_method(self) -> None:
        # Reset the module state before each test so we start clean.
        import src.mesh._aiocoap_patches as mod

        mod._APPLIED.clear()
        # Remove the patches from the classes if a previous test applied them.
        from aiocoap.transports.udp6 import MessageInterfaceUDP6
        from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

        if "_fatal_error" in RecvmsgSelectorDatagramTransport.__dict__:
            del RecvmsgSelectorDatagramTransport._fatal_error  # type: ignore[attr-defined]
        for attr, key in (
            ("datagram_errqueue_received", "icmp_reader_stall.errqueue"),
            ("error_received", "icmp_reader_stall.error_received"),
        ):
            if key in mod._ORIGINALS:
                setattr(MessageInterfaceUDP6, attr, mod._ORIGINALS.pop(key))

    def test_apply_once_patches_class(self) -> None:
        """After apply(), _fatal_error exists on RecvmsgSelectorDatagramTransport."""
        from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

        import src.mesh._aiocoap_patches as mod

        assert "_fatal_error" not in RecvmsgSelectorDatagramTransport.__dict__

        mod.apply()

        assert "_fatal_error" in RecvmsgSelectorDatagramTransport.__dict__
        assert "issue_212" in mod._APPLIED

    def test_apply_twice_does_not_overwrite(self) -> None:
        """Calling apply() twice assigns _fatal_error exactly once."""
        from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

        import src.mesh._aiocoap_patches as mod

        mod.apply()
        first_ref = RecvmsgSelectorDatagramTransport.__dict__["_fatal_error"]

        mod.apply()
        second_ref = RecvmsgSelectorDatagramTransport.__dict__["_fatal_error"]

        assert first_ref is second_ref

    def test_apply_noop_if_method_already_defined(self) -> None:
        """apply() is a no-op if _fatal_error already exists on the class."""
        from aiocoap.util.asyncio.recvmsg import RecvmsgSelectorDatagramTransport

        import src.mesh._aiocoap_patches as mod

        sentinel = object()
        RecvmsgSelectorDatagramTransport._fatal_error = sentinel  # type: ignore[attr-defined]

        mod.apply()

        # The pre-existing method must NOT be overwritten.
        assert RecvmsgSelectorDatagramTransport.__dict__["_fatal_error"] is sentinel
        # And the module guard should not add "issue_212" since we didn't patch.
        assert "issue_212" not in mod._APPLIED

    def test_apply_logs_each_patch_once(self, caplog: pytest.LogCaptureFixture) -> None:
        """apply() logs one INFO line per patch, and nothing on a second call."""
        import logging

        import src.mesh._aiocoap_patches as mod

        with caplog.at_level(logging.INFO, logger="src.mesh._aiocoap_patches"):
            mod.apply()
            first_pass = len([r for r in caplog.records if r.levelname == "INFO"])
            mod.apply()  # second call must not log again
            second_pass = len([r for r in caplog.records if r.levelname == "INFO"])

        messages = " ".join(r.message for r in caplog.records if r.levelname == "INFO")
        assert first_pass == len(mod._APPLIED), "each applied patch should announce itself once"
        assert second_pass == first_pass, "re-applying must be silent"
        assert "issue_212" in messages
        assert "RecvmsgSelectorDatagramTransport._fatal_error" in messages
        assert "icmp_reader_stall" in messages

    def test_reapply_after_state_reset_does_not_self_wrap(self) -> None:
        """Clearing _APPLIED must not make a patch delegate to itself.

        The icmp_reader_stall patch stores the upstream callable it forwards
        to. Capturing an already-patched method would build an infinite
        delegation loop, and the only visible symptom would be a
        RecursionError under real traffic.
        """
        from aiocoap.transports.udp6 import MessageInterfaceUDP6

        import src.mesh._aiocoap_patches as mod

        mod.apply()
        patched = MessageInterfaceUDP6.datagram_errqueue_received

        mod._APPLIED.clear()
        mod.apply()

        assert MessageInterfaceUDP6.datagram_errqueue_received is patched
        assert mod._ORIGINALS["icmp_reader_stall.errqueue"] is not patched


class TestPatchedFatalError:
    """_patched_fatal_error must log and tear the transport down."""

    def test_closes_the_transport(self) -> None:
        """_patched_fatal_error(self, exc) calls self.close().

        Not ``self._force_close(exc)``: that method does not exist on
        RecvmsgSelectorDatagramTransport in 0.4.17, so calling it would raise an
        AttributeError from inside the handler for the original error. close()
        is the only teardown the class has.
        """
        from src.mesh._aiocoap_patches import _patched_fatal_error

        mock_self = MagicMock(spec=["close"])
        exc = OSError("sendmsg failed")

        _patched_fatal_error(mock_self, exc)

        mock_self.close.assert_called_once_with()

    def test_closes_the_transport_with_custom_message(self) -> None:
        """_patched_fatal_error accepts an optional message kwarg."""
        from src.mesh._aiocoap_patches import _patched_fatal_error

        mock_self = MagicMock(spec=["close"])
        exc = OSError("test")

        _patched_fatal_error(mock_self, exc, message="Custom fatal message")

        mock_self.close.assert_called_once_with()

    def test_logs_at_error_level(self, caplog: pytest.LogCaptureFixture) -> None:
        """_patched_fatal_error logs at ERROR level with exc info."""
        import logging

        from src.mesh._aiocoap_patches import _patched_fatal_error

        mock_self = MagicMock()
        exc = OSError("sendmsg failed on closed socket")

        with caplog.at_level(logging.ERROR, logger="src.mesh._aiocoap_patches"):
            _patched_fatal_error(mock_self, exc)

        error_records = [r for r in caplog.records if r.levelname == "ERROR"]
        assert len(error_records) >= 1
        assert "aiocoap transport fatal error" in error_records[0].message
