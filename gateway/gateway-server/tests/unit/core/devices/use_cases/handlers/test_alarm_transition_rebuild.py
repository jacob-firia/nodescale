# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""An alarm transition rebuilds the device's cached view model.

A view model carries the device's live alarm count, whether any is
unacknowledged, and the status derived from them. Those are read when the VM
is built, and the poll that builds it runs before the alarm handler and before
the offline alarm is raised. A device that keeps polling picks the new count up
on its next poll; one that went offline is not polled again for a while, and an
acknowledgement has no poll behind it at all. So a transition has to rebuild the
VM itself.

It does so after the transition, not inside it: listeners run while the alarm
manager is mid-change (an acknowledged alarm is still in the active set when
they fire), so a VM built there would count the alarm being cleared.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.alarms.entities.alarm_events import AlarmEvent
from src.core.alarms.use_cases.alarm_manager import AlarmRegistry
from src.core.devices.aggregate.view_model_cache import ViewModelCache
from src.core.devices.enums import NodeStatusEnum
from src.core.devices.use_cases.handlers.view_model_cache_handler import make_alarm_transition_rebuilder

pytestmark = pytest.mark.unit

MAC = "AA:BB:CC:DD:EE:01"
WP = "N-1"
ALARM_BIT = 7


class _VM:
    def __init__(self, **fields: Any) -> None:
        self.fields = fields
        self.quality = "good"

    def model_dump(self, **_: Any) -> dict[str, Any]:
        return dict(self.fields)


class _Fleet:
    """One online device, an alarm registry, and the cache its rebuilds land in."""

    def __init__(self, *, enabled: bool = True, on_the_loop: bool = False) -> None:
        self.builds: list[dict[str, Any]] = []
        self.cache = ViewModelCache(node_vm_builder=self._build)
        self.registry = AlarmRegistry()
        node = SimpleNamespace(device_id=MAC, is_online=True, get_feature_data=lambda _fs: None)
        node_registry = MagicMock()
        node_registry.get.side_effect = lambda mac: node if mac == MAC else None
        node_registry.device_for_node.side_effect = lambda wid: MAC if wid == WP else None
        store = MagicMock()
        store.query.return_value = [SimpleNamespace(device_id=MAC, node_id=WP, name="Row 1", is_detached=False)]
        settings = MagicMock()
        settings.get_view_model_cache_enabled.return_value = enabled
        context = MagicMock()
        context.build_for_node.return_value = {}
        self.deferred: list[Any] = []
        self.listener = make_alarm_transition_rebuilder(
            store=store,
            cache=self.cache,
            node_registry=node_registry,
            context_service=context,
            settings_service=settings,
            alarm_registry=self.registry,
            # By default the rebuild is queued on the running event loop.
            **({} if on_the_loop else {"defer": self.deferred.append}),
        )
        self.registry.add_transition_listener(self.listener)
        self.manager = self.registry.get_or_create(WP)

    def _build(self, **kwargs: Any) -> _VM:
        fields = {k: kwargs[k] for k in ("active_alarm_count", "has_unacknowledged", "node_status")}
        self.builds.append(fields)
        return _VM(**fields)

    def alarm(self, *, active: bool, bit: int = ALARM_BIT, device_id: str = MAC) -> None:
        self.manager.process_alarm_events(
            [
                AlarmEvent(
                    node_id=WP,
                    device_id=device_id,
                    alarm_id=bit,
                    is_active=active,
                    causality="binary",
                    event_type="alarm_active" if active else "alarm_rtn",
                    feature_set="envsns",
                    message="Sensor board absent",
                )
            ]
        )

    def run_deferred(self) -> None:
        pending, self.deferred[:] = list(self.deferred), []
        for fn in pending:
            fn()

    def served(self) -> dict[str, Any]:
        vm = self.cache.get_node_vm(WP)
        assert vm is not None
        return vm.fields


def test_a_raised_alarm_is_counted_once_the_transition_is_over() -> None:
    fleet = _Fleet()

    fleet.alarm(active=True)
    assert fleet.builds == [], "rebuilt while the alarm manager was mid-transition"
    fleet.run_deferred()

    assert fleet.served() == {
        "active_alarm_count": 1,
        "has_unacknowledged": True,
        "node_status": NodeStatusEnum.ALARM,
    }


def test_a_burst_of_transitions_rebuilds_the_device_once() -> None:
    fleet = _Fleet()

    fleet.alarm(active=True, bit=7)
    fleet.alarm(active=True, bit=8)
    fleet.alarm(active=True, bit=9)
    fleet.run_deferred()

    assert len(fleet.builds) == 1
    assert fleet.served()["active_alarm_count"] == 3


def test_an_acknowledgement_is_served_as_cleared() -> None:
    """At the moment its listeners run, an acknowledged alarm is still in the active set."""
    fleet = _Fleet()
    fleet.alarm(active=True)
    fleet.alarm(active=False)
    fleet.run_deferred()
    [alarm] = fleet.manager.active_alarms.values()

    assert fleet.manager.acknowledge_alarm_by_id(WP, alarm.id, "operator")
    fleet.run_deferred()

    assert fleet.served() == {
        "active_alarm_count": 0,
        "has_unacknowledged": False,
        "node_status": NodeStatusEnum.NORMAL,
    }


def test_an_alarm_without_a_device_id_is_traced_through_its_node() -> None:
    fleet = _Fleet()

    fleet.alarm(active=True, device_id="")
    fleet.run_deferred()

    assert fleet.served()["active_alarm_count"] == 1


def test_nothing_is_rebuilt_while_the_cache_is_switched_off() -> None:
    fleet = _Fleet(enabled=False)

    fleet.alarm(active=True)
    fleet.run_deferred()

    assert fleet.builds == []


async def test_on_the_event_loop_the_rebuild_runs_on_the_next_turn() -> None:
    fleet = _Fleet(on_the_loop=True)

    fleet.alarm(active=True)
    assert fleet.builds == []
    await asyncio.sleep(0)

    assert fleet.served()["active_alarm_count"] == 1
