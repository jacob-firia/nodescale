# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

import pytest

from src.simulation.mock.behaviors.world_tags import WorldTag, WorldTagRegistry


@pytest.mark.unit
class TestWorldTagRegistration:
    def test_register_returns_world_tag(self) -> None:
        reg = WorldTagRegistry()
        tag = reg.register(0xABC123, name="welder")
        assert isinstance(tag, WorldTag)
        assert tag.mac == 0xABC123
        assert tag.name == "welder"

    def test_register_without_name(self) -> None:
        reg = WorldTagRegistry()
        tag = reg.register(0xABC123)
        assert tag.mac == 0xABC123
        assert tag.name is None

    def test_register_idempotent_same_name(self) -> None:
        reg = WorldTagRegistry()
        first = reg.register(0xABC, name="welder")
        second = reg.register(0xABC, name="welder")
        assert first is second

    def test_register_updates_name_when_changed(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="old_name")
        tag = reg.register(0xABC, name="new_name")
        assert tag.name == "new_name"

    def test_name_update_removes_old_name(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xAABBCC, name="old-name")
        reg.register(0xAABBCC, name="new-name")
        with pytest.raises(KeyError):
            reg.resolve("old-name")

    def test_resolve_by_int_mac(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="welder")
        assert reg.resolve(0xABC).mac == 0xABC

    def test_resolve_by_hex_string_mac(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="welder")
        assert reg.resolve("0xABC").mac == 0xABC

    def test_resolve_by_name(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="welder")
        assert reg.resolve("welder").mac == 0xABC

    def test_resolve_unknown_raises(self) -> None:
        reg = WorldTagRegistry()
        with pytest.raises(KeyError):
            reg.resolve("phantom")

    def test_get_by_mac_returns_none_for_unknown(self) -> None:
        reg = WorldTagRegistry()
        assert reg.get_by_mac(0xDEAD) is None

    def test_get_by_name_returns_none_for_unknown(self) -> None:
        reg = WorldTagRegistry()
        assert reg.get_by_name("nobody") is None

    def test_all_tags_lists_registered(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="a")
        reg.register(0xDEF, name="b")
        assert {t.mac for t in reg.all_tags()} == {0xABC, 0xDEF}


@pytest.mark.unit
class TestWorldTagObservations:
    def test_record_observation_adds_observer(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.record_observation(0xABC, "sensor-1")
        assert reg.observers(0xABC) == ["sensor-1"]

    def test_record_observation_is_idempotent(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.record_observation(0xABC, "sensor-1")
        reg.record_observation(0xABC, "sensor-1")
        assert reg.observers(0xABC) == ["sensor-1"]

    def test_record_observation_supports_multiple_observers(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.record_observation(0xABC, "sensor-1")
        reg.record_observation(0xABC, "thermal-2")
        assert set(reg.observers(0xABC)) == {"sensor-1", "thermal-2"}

    def test_drop_observation_removes_observer(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.record_observation(0xABC, "sensor-1")
        reg.drop_observation(0xABC, "sensor-1")
        assert reg.observers(0xABC) == []

    def test_drop_observation_is_noop_for_unknown_observer(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.drop_observation(0xABC, "nobody")
        assert reg.observers(0xABC) == []

    def test_drop_observation_cleans_up_empty_set(self) -> None:
        # When the last observer is removed, the MAC key is fully cleaned from
        # _observers so dict-key presence is meaningful.
        reg = WorldTagRegistry()
        reg.register(0xABC)
        reg.record_observation(0xABC, "sensor-1")
        reg.drop_observation(0xABC, "sensor-1")
        # Internal-state check: the cleanup is the contract.
        assert 0xABC not in reg._observers
        # External-state check: still appears empty via public API.
        assert reg.observers(0xABC) == []

    def test_record_observation_rejects_unregistered_mac(self) -> None:
        reg = WorldTagRegistry()
        with pytest.raises(KeyError, match="not registered"):
            reg.record_observation(0xDEAD, "sensor-1")

    def test_unregister_returns_observers_for_cascade(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="welder")
        reg.record_observation(0xABC, "sensor-1")
        reg.record_observation(0xABC, "sensor-2")
        affected = reg.unregister(0xABC)
        assert set(affected) == {"sensor-1", "sensor-2"}

    def test_unregister_removes_from_registry(self) -> None:
        reg = WorldTagRegistry()
        reg.register(0xABC, name="welder")
        reg.unregister(0xABC)
        assert reg.get_by_mac(0xABC) is None
        assert reg.get_by_name("welder") is None

    def test_unregister_unknown_mac_returns_empty_list(self) -> None:
        reg = WorldTagRegistry()
        assert reg.unregister(0xDEAD) == []
