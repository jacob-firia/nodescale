# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Verify TransportNodeProxy is purely transport — no domain mutation."""

from unittest.mock import MagicMock

from src.core.devices.use_cases.property_sync_manager import PropertySyncManager
from src.mesh.feature_data import ConnectionStatus
from src.mesh.node_proxy import TransportNodeProxy


def _make_proxy(mac: str = "AABBCCDDEEFF") -> TransportNodeProxy:
    return TransportNodeProxy(mac, "coap://[fd00::1]:5683", sync_manager=PropertySyncManager(device_id=mac))


def test_proxy_does_not_own_feature_accumulator():
    proxy = _make_proxy()
    assert not hasattr(proxy, "_accumulator"), (
        "TransportNodeProxy must not own a FeatureAccumulator — "
        "feature merging belongs in the domain phase of the ingestion pipeline."
    )


def test_proxy_has_no_accumulator_delegation_methods():
    """The proxy exposes no accumulator methods; feature data lives on the Node aggregate."""
    proxy = _make_proxy()
    for method in ("update_from_get_response", "get_reported_data", "get_feature_set"):
        assert not hasattr(
            proxy, method
        ), f"TransportNodeProxy must not expose {method} — feature data lives on the domain Node aggregate."


def test_proxy_str_still_works():
    """__str__ produces a string without reading feature sets."""
    proxy = _make_proxy()
    s = str(proxy)
    assert "AABBCCDDEEFF" in s


def test_proxy_mark_online_returns_bool_from_offline():
    proxy = _make_proxy()
    proxy.status = ConnectionStatus.OFFLINE
    assert proxy.mark_online() is True


def test_proxy_mark_online_returns_false_when_already_online():
    proxy = _make_proxy()
    proxy.status = ConnectionStatus.ONLINE
    assert proxy.mark_online() is False


def test_proxy_record_successful_response_returns_bool_from_offline():
    proxy = _make_proxy()
    proxy.status = ConnectionStatus.OFFLINE
    assert proxy.record_successful_response() is True


def test_proxy_record_failed_poll_returns_true_on_crossover():
    proxy = _make_proxy()
    proxy.status = ConnectionStatus.ONLINE
    assert proxy.record_failed_poll(max_failed_polls=1) is True


def test_proxy_record_failed_poll_returns_false_when_unknown():
    proxy = _make_proxy()
    # UNKNOWN -> OFFLINE is not a transition per the spec.
    assert proxy.record_failed_poll(max_failed_polls=1) is False


def test_proxy_is_detached_defaults_to_false():
    proxy = _make_proxy()
    assert proxy.is_detached is False


def test_proxy_is_detached_can_be_set_and_cleared():
    proxy = _make_proxy()
    proxy.is_detached = True
    assert proxy.is_detached is True
    proxy.is_detached = False
    assert proxy.is_detached is False


def test_apply_reported_state_runs_when_not_detached():
    """Default path: forward both calls to the sync manager."""
    proxy = _make_proxy()
    proxy._sync_manager = MagicMock()
    full_state = {"envsns": {"sample_interval": 2}}
    nv_registry = {"envsns": {"temp_high"}}

    proxy.apply_reported_state(full_state, nv_registry)

    proxy._sync_manager.process_reported_values.assert_called_once_with(full_state)
    proxy._sync_manager.capture_nv_defaults.assert_called_once_with(full_state, nv_registry)


def test_apply_reported_state_skips_both_when_detached():
    """Detached: neither sync-manager call may run."""
    proxy = _make_proxy()
    proxy._sync_manager = MagicMock()
    proxy.is_detached = True

    proxy.apply_reported_state({"envsns": {"sample_interval": 2}}, {"envsns": {"x"}})

    proxy._sync_manager.process_reported_values.assert_not_called()
    proxy._sync_manager.capture_nv_defaults.assert_not_called()


def test_proxy_needs_full_read_defaults_to_false():
    proxy = _make_proxy()
    assert proxy.needs_full_read is False


def test_proxy_last_poll_was_full_read_defaults_to_false():
    proxy = _make_proxy()
    assert proxy.last_poll_was_full_read is False


def test_proxy_needs_full_read_can_be_set_and_cleared():
    proxy = _make_proxy()
    proxy.needs_full_read = True
    assert proxy.needs_full_read is True
    proxy.needs_full_read = False
    assert proxy.needs_full_read is False


def test_proxy_last_poll_was_full_read_can_be_set_and_cleared():
    proxy = _make_proxy()
    proxy.last_poll_was_full_read = True
    assert proxy.last_poll_was_full_read is True
    proxy.last_poll_was_full_read = False
    assert proxy.last_poll_was_full_read is False
