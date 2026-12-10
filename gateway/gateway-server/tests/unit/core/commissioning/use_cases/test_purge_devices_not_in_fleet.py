# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit: purge_devices_not_in_fleet deletes only devices outside the keep-set.

Backs the fleet-swap fix: on a fleet swap, scenario /run purges the
prior fleet's commissioned devices via this helper (reusing delete_device_fully).
These tests pin the selection logic (keep vs purge) and the best-effort behaviour
without a real store/registry; the end-to-end purge is covered by the
end-to-end fleet-swap test.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from src.core.commissioning.use_cases.commands import commission_device

pytestmark = pytest.mark.unit


def _cfg(device_id: str) -> SimpleNamespace:
    return SimpleNamespace(node_id=f"node-{device_id}", device_id=device_id)


def test_deletes_only_devices_not_in_keep_set(monkeypatch: pytest.MonkeyPatch) -> None:
    configs = [_cfg("dev-a"), _cfg("tst_node-8"), _cfg("node-1"), _cfg("tst_node-9")]
    monkeypatch.setattr(commission_device, "get_all_configs", lambda _store: configs)

    deleted: list[str] = []

    def _record(*args: object, **_kwargs: object) -> None:
        # delete_device_fully's last positional arg is the node_id.
        deleted.append(cast("str", args[-1]))

    monkeypatch.setattr(commission_device, "delete_device_fully", _record)

    # dev-b / dev-c are in the keep-set even though they have no config here — the
    # new fleet's not-yet-commissioned nodes must never be purged.
    keep = {"dev-a", "dev-b", "dev-c", "node-1"}
    deps: list[Any] = [object()] * 10  # the 10 collaborators are unused (get_all_configs + delete patched)
    count = commission_device.purge_devices_not_in_fleet(*deps, keep_device_ids=keep)

    assert count == 2
    assert set(deleted) == {"node-tst_node-8", "node-tst_node-9"}


def test_is_best_effort_when_a_delete_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commission_device, "get_all_configs", lambda _store: [_cfg("ghost-1"), _cfg("ghost-2")])

    attempted: list[str] = []

    def _record(*args: object, **_kwargs: object) -> None:
        wp = cast("str", args[-1])
        attempted.append(wp)
        if wp == "node-ghost-1":
            raise RuntimeError("boom")

    monkeypatch.setattr(commission_device, "delete_device_fully", _record)

    deps: list[Any] = [object()] * 10
    count = commission_device.purge_devices_not_in_fleet(*deps, keep_device_ids=set())

    # Both attempted despite the first raising; only the successful delete is counted.
    assert attempted == ["node-ghost-1", "node-ghost-2"]
    assert count == 1
