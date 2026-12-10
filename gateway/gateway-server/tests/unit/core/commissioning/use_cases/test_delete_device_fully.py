# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for the delete_device_fully orchestration use case."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.commissioning.use_cases.commands.commission_device import delete_device_fully
from src.core.devices.exceptions import NodeNotFoundError
from src.core.devices.records import NodeConfig, PropertySyncSnapshot
from src.infrastructure.store.store import Store

pytestmark = pytest.mark.unit

MAC = "aa:bb:cc:dd:ee:ff"
WP_ID = "wp-test-1"


def _make_store(*, with_config: bool = True) -> Store:
    store = Store()
    store.register(NodeConfig)
    if with_config:
        store.put(
            NodeConfig,
            WP_ID,
            NodeConfig(node_id=WP_ID, device_id=MAC, name="Test"),
        )
    return store


def _mocks() -> dict:
    return {
        "node_service": MagicMock(),
        "alarm_registry": MagicMock(),
        "device_registry": MagicMock(),
        "alarm_config_cache": MagicMock(),
        "temp_trends_registry": MagicMock(),
        "device_event_log": MagicMock(),
        "view_model_cache": MagicMock(),
        "mesh_service": MagicMock(),
        "rollout_membership": MagicMock(),
    }


class TestDeleteDeviceFully:
    def _call(self, store: Store, m: dict, node_id: str = WP_ID, **kwargs: Any) -> None:
        delete_device_fully(
            store,
            m["node_service"],
            m["alarm_registry"],
            m["device_registry"],
            m["alarm_config_cache"],
            m["temp_trends_registry"],
            m["device_event_log"],
            m["view_model_cache"],
            m["mesh_service"],
            m["rollout_membership"],
            node_id,
            **kwargs,
        )

    def test_raises_not_found_when_config_missing(self) -> None:
        store = _make_store(with_config=False)
        with pytest.raises(NodeNotFoundError):
            self._call(store, _mocks())

    def test_all_cleanup_steps_called_with_correct_keys(self) -> None:
        store = _make_store()
        m = _mocks()
        self._call(store, m)

        m["device_registry"].remove.assert_called_once_with(MAC)
        m["alarm_config_cache"].clear_node.assert_called_once_with(WP_ID)
        m["temp_trends_registry"].remove.assert_called_once_with(MAC)
        m["device_event_log"].remove.assert_called_once_with(MAC)
        m["view_model_cache"].evict.assert_called_once_with(MAC)
        m["mesh_service"].release_node.assert_called_once_with(MAC)
        m["rollout_membership"].remove_node_from_active_rollouts.assert_called_once_with(WP_ID)

    def test_each_pack_hook_is_called_with_the_node_id_and_mac(self) -> None:
        store = _make_store()
        m = _mocks()
        seen: list[tuple[str, str]] = []
        self._call(store, m, on_removed=(lambda wp, mac: seen.append((wp, mac)),))
        assert seen == [(WP_ID, MAC)]

    def test_a_failing_pack_hook_does_not_abort_the_rest(self, caplog: pytest.LogCaptureFixture) -> None:
        """One pack's cleanup raising is logged; the next hook and the core removal still run."""
        store = _make_store()
        m = _mocks()
        after = MagicMock()

        def forget_probe(_wp: str, _mac: str) -> None:
            raise RuntimeError("boom")

        self._call(store, m, on_removed=(forget_probe, after))
        after.assert_called_once_with(WP_ID, MAC)
        assert store.get(NodeConfig, WP_ID) is None
        assert "forget_probe" in caplog.text

    def test_no_pack_hooks_still_deletes(self, caplog: pytest.LogCaptureFixture) -> None:
        """A product whose packs keep nothing per device deletes with the core's steps alone."""
        store = _make_store()
        self._call(store, _mocks())
        assert store.get(NodeConfig, WP_ID) is None
        assert "cleanup step" not in caplog.text

    def test_core_removal_called_last(self) -> None:
        """decommission_device (= store.delete) fires after all cleanup."""
        store = _make_store()
        m = _mocks()
        call_order: list[str] = []

        m["device_registry"].remove.side_effect = lambda *a: call_order.append("device_registry")
        m["mesh_service"].release_node.side_effect = lambda *a: call_order.append("mesh")
        m["rollout_membership"].remove_node_from_active_rollouts.side_effect = lambda *a: call_order.append(
            "rollout"
        )

        original_delete = store.delete

        def tracked_delete(*a: object, **kw: object) -> object:
            call_order.append("store.delete")
            return original_delete(*a, **kw)

        store.delete = tracked_delete  # type: ignore[method-assign]

        self._call(store, m)

        assert call_order.index("device_registry") < call_order.index("store.delete")
        assert call_order.index("mesh") < call_order.index("store.delete")
        assert call_order.index("rollout") < call_order.index("store.delete")
        assert call_order[-1] == "store.delete"

    def test_one_cleanup_failure_does_not_abort_rest(self) -> None:
        """A thrown exception in one cleanup step must not prevent others."""
        store = _make_store()
        m = _mocks()
        m["device_registry"].remove.side_effect = RuntimeError("boom")

        # All other steps must still be called despite the failure above
        self._call(store, m)

        m["mesh_service"].release_node.assert_called_once_with(MAC)
        m["rollout_membership"].remove_node_from_active_rollouts.assert_called_once_with(WP_ID)
        # Core removal must still fire
        assert store.get(NodeConfig, WP_ID) is None

    def test_node_config_removed_from_store(self) -> None:
        store = _make_store()
        self._call(store, _mocks())
        assert store.get(NodeConfig, WP_ID) is None

    def test_the_sync_targets_go_too(self) -> None:
        # A device re-commissioned under the same node id must not be
        # pushed the deleted one's NV goals, and the rows must not linger.
        store = _make_store()
        store.register(PropertySyncSnapshot, persistent=True)
        flushed: list[tuple[type, str, object]] = []
        store.set_persistence_callback(lambda t, k, r: flushed.append((t, k, r)))
        store.put(PropertySyncSnapshot, WP_ID, PropertySyncSnapshot(node_id=WP_ID, entries={}))
        self._call(store, _mocks())
        assert store.get(PropertySyncSnapshot, WP_ID) is None
        assert flushed[-1] == (PropertySyncSnapshot, WP_ID, None)

    def test_a_store_without_sync_targets_is_fine(self) -> None:
        store = _make_store()
        self._call(store, _mocks())
        assert store.get(NodeConfig, WP_ID) is None
