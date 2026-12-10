# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for stuck_transport_errno cause-chain walker."""

import errno

import aiocoap.error
import pytest

from src.mesh.transport_errors import (
    STUCK_TRANSPORT_ERRNOS,
    stuck_transport_errno,
)


@pytest.mark.unit
def test_returns_errno_for_direct_oserror_econnrefused():
    exc = OSError(errno.ECONNREFUSED, "Connection refused")
    assert stuck_transport_errno(exc) == errno.ECONNREFUSED


@pytest.mark.unit
def test_returns_errno_via_cause_chain():
    inner = OSError(errno.ECONNREFUSED, "Connection refused")
    wrapped = aiocoap.error.NetworkError(str(inner))
    wrapped.__cause__ = inner
    assert stuck_transport_errno(wrapped) == errno.ECONNREFUSED


@pytest.mark.unit
def test_returns_errno_via_context_chain():
    inner = OSError(errno.EHOSTUNREACH, "No route to host")
    wrapped = aiocoap.error.NetworkError("wrapped")
    wrapped.__context__ = inner
    assert stuck_transport_errno(wrapped) == errno.EHOSTUNREACH


@pytest.mark.unit
def test_returns_none_for_unrelated_oserror():
    exc = OSError(errno.EACCES, "Permission denied")
    assert stuck_transport_errno(exc) is None


@pytest.mark.unit
def test_returns_none_for_non_oserror():
    exc = ValueError("not a transport error")
    assert stuck_transport_errno(exc) is None


@pytest.mark.unit
def test_handles_circular_cause_chain():
    a = OSError(errno.EACCES, "a")
    b = OSError(errno.EBADF, "b")
    a.__cause__ = b
    b.__cause__ = a  # circular
    # Should terminate and return EBADF (in chain) without infinite loop
    assert stuck_transport_errno(a) == errno.EBADF


@pytest.mark.unit
@pytest.mark.parametrize("err", sorted(STUCK_TRANSPORT_ERRNOS))
def test_all_stuck_errnos_are_detected(err: int):
    exc = OSError(err, f"errno {err}")
    assert stuck_transport_errno(exc) == err
