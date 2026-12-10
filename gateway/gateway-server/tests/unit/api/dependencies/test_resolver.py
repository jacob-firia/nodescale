# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the shared `_resolve_from_state` helper."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import Request

from src.api.dependencies._resolver import _resolve_from_state
from src.infrastructure.errors import ApiError


def _make_request(state: SimpleNamespace) -> Request:
    """Build a Request whose `app.state` is the given namespace."""
    scope = {
        "type": "http",
        "app": SimpleNamespace(state=state),
    }
    return Request(scope)


class _Sentinel:
    """A type used solely to exercise the cast()."""


def test_returns_value_when_attribute_present() -> None:
    sentinel = _Sentinel()
    request = _make_request(SimpleNamespace(my_singleton=sentinel))

    result = _resolve_from_state(request, "my_singleton", _Sentinel)

    assert result is sentinel


def test_raises_503_when_attribute_missing() -> None:
    request = _make_request(SimpleNamespace())

    with pytest.raises(ApiError) as exc_info:
        _resolve_from_state(request, "my_singleton", _Sentinel)

    assert exc_info.value.status == 503
    assert "my_singleton" in (exc_info.value.detail or "")
    assert exc_info.value.type_uri == "urn:problem-type:service-unavailable"


def test_raises_503_when_attribute_is_none() -> None:
    request = _make_request(SimpleNamespace(my_singleton=None))

    with pytest.raises(ApiError) as exc_info:
        _resolve_from_state(request, "my_singleton", _Sentinel)

    assert exc_info.value.status == 503
    assert "my_singleton" in (exc_info.value.detail or "")
