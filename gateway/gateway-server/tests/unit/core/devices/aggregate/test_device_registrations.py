# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A pack's device registrations: each builds its own registry and is routed polls by the device registry."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from src.core.devices.aggregate.device_aggregate import DeviceRegistry
from src.core.devices.aggregate.kind_registration import DeviceTypeRegistration, with_new_registries
from src.core.devices.device_domain import NodeIndex
from src.core.devices.node_domain import Node, NodeRegistry
from src.mesh.features_desc import NODE_SET

pytestmark = pytest.mark.unit

DEV = "aa:bb:cc:00:00:01"


class _Sub:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.polled = 0


class _Registry:
    def __init__(self) -> None:
        self.store: dict[str, _Sub] = {}

    def get(self, device_id: str) -> _Sub | None:
        return self.store.get(device_id)

    def get_or_create(self, device_id: str) -> _Sub:
        return self.store.setdefault(device_id, _Sub())

    def remove(self, device_id: str) -> None:
        self.store.pop(device_id, None)


def _ingest_envsns(sub: Any, raw: Any) -> None:
    sub.data = raw.get("envsns") or {}


def _count_poll(sub: Any, _node: Node) -> None:
    sub.polled += 1


PROBE = DeviceTypeRegistration(
    kind="probe",
    ingest=_ingest_envsns,
    discriminators=frozenset({"envsns"}),
    registry=_Registry,
    on_online_poll=_count_poll,
)


def _registry(*registrations: DeviceTypeRegistration) -> DeviceRegistry:
    return DeviceRegistry(
        NodeRegistry(), MagicMock(), NodeIndex(), registrations=with_new_registries(registrations)
    )


def _probes(registry: DeviceRegistry) -> _Registry:
    sub_registry = registry.sub_registry("probe")
    assert isinstance(sub_registry, _Registry)
    return sub_registry


def _ingest(registry: DeviceRegistry, data: dict[str, Any] | None, status: str = "online") -> None:
    registry.ingest(DEV, data, status=status, poll_count=1, response_count=1, failed_polls=0, last_seen=1.0, uri=None)


class TestWithNewRegistries:
    def test_each_call_builds_fresh_registries_in_order(self) -> None:
        other = DeviceTypeRegistration(kind="other", registry=_Registry)
        first = with_new_registries([PROBE, other])
        second = with_new_registries([PROBE, other])
        assert [registration.kind for registration, _ in first] == ["probe", "other"]
        assert all(a is not b for (_, a), (_, b) in zip(first, second, strict=True))

    def test_a_registration_with_no_registry_is_refused(self) -> None:
        with pytest.raises(ValueError, match="'bare' has no registry"):
            with_new_registries([DeviceTypeRegistration(kind="bare")])

    def test_two_registrations_of_one_kind_are_refused(self) -> None:
        with pytest.raises(ValueError, match="'probe' is registered twice"):
            with_new_registries([PROBE, PROBE])


class TestDeviceRegistry:
    def test_with_no_registrations_a_device_still_ingests_and_lists(self) -> None:
        registry = _registry()
        _ingest(registry, {"envsns": {"temp": 21.0}})
        device = registry.get(DEV)
        assert device is not None
        assert device.sub_aggregate("probe") is None
        assert registry.sub_registry("probe") is None

    def test_a_registered_kind_routes_and_reads_back_by_kind(self) -> None:
        registry = _registry(PROBE)
        _ingest(registry, {"envsns": {"temp": 21.0}})
        sub_registry = registry.sub_registry("probe")
        assert isinstance(sub_registry, _Registry)
        sub = sub_registry.get(DEV)
        assert sub is not None
        assert sub.data == {"temp": 21.0}
        device = registry.get(DEV)
        assert device is not None
        assert device.sub_aggregate("probe") is sub

    def test_the_poll_hook_runs_on_every_answered_poll_of_a_device_holding_the_kind(self) -> None:
        registry = _registry(PROBE)
        _ingest(registry, {"envsns": {"temp": 21.0}})
        _ingest(registry, None)
        _ingest(registry, None, status="offline")
        sub = _probes(registry).get(DEV)
        assert sub is not None
        assert sub.polled == 2

    def test_the_poll_hook_skips_a_device_without_the_kind(self) -> None:
        registry = _registry(PROBE)
        _ingest(registry, {NODE_SET: {"uptime": 1}})
        assert _probes(registry).get(DEV) is None
