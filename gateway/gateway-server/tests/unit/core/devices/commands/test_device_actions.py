# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for device_actions use cases.

Patching strategy: device_actions imports set_single_property and get_config
at module level, so the tests patch the names in device_actions itself.
"""

from unittest.mock import MagicMock

import src.core.devices.use_cases.commands.device_actions as _actions_mod
from src.core.devices.use_cases.commands.device_actions import identify_device
from src.mesh.features_desc import NODE_SET


def test_identify_device_routes_through_canonical_write(monkeypatch):
    """identify_device must call set_single_property, not mesh_service directly."""
    from src.core.observability.use_cases.source_taxonomy import (
        SourceKind,
        SourceSubsystem,
    )

    store = MagicMock()
    mesh_service = MagicMock()
    config = MagicMock()
    config.device_id = "AABBCCDDEEFF"

    called = {}

    def fake_set_single(*, store, mesh_service, node_id, feature_set, prop_name, value, **kwargs):
        called["args"] = (node_id, feature_set, prop_name, value)
        called["kwargs"] = kwargs
        del store, mesh_service  # keyword-match placeholders; not inspected
        response = MagicMock()
        response.status = "queued"
        return response

    monkeypatch.setattr(_actions_mod, "set_single_property", fake_set_single)
    monkeypatch.setattr(_actions_mod, "get_config", lambda _s, _w: config)

    result = identify_device(store, mesh_service, "node-1", active=True)

    assert called["args"] == ("node-1", NODE_SET, "do_id", True)
    # Identify is tagged OPERATOR/IDENTIFY.
    assert called["kwargs"].get("source") == (
        SourceKind.OPERATOR,
        SourceSubsystem.IDENTIFY,
    )
    assert result is True
    # Critical: no direct mesh_service.set_desired_property call
    mesh_service.set_desired_property.assert_not_called()


def test_identify_device_returns_false_when_node_missing(monkeypatch):
    store = MagicMock()
    mesh_service = MagicMock()
    monkeypatch.setattr(_actions_mod, "get_config", lambda _s, _w: None)
    assert identify_device(store, mesh_service, "missing", active=True) is False


def test_identify_device_returns_false_on_domain_exception(monkeypatch):
    """identify_device returns False when set_single_property raises a known domain exception."""
    from src.core.devices.exceptions import MeshNodeNotFoundError

    store = MagicMock()
    mesh_service = MagicMock()
    config = MagicMock()
    config.device_id = "AABBCCDDEEFF"

    def raise_domain_error(*_args, **_kwargs):
        raise MeshNodeNotFoundError("AABBCCDDEEFF")

    monkeypatch.setattr(_actions_mod, "get_config", lambda _s, _w: config)
    monkeypatch.setattr(_actions_mod, "set_single_property", raise_domain_error)
    assert identify_device(store, mesh_service, "node-1", active=True) is False
    mesh_service.set_desired_property.assert_not_called()
