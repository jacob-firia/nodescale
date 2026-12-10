# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Open vocabularies: the core's members, and the values packs register beyond them."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from src.composition.contract import PackRegistration
from src.composition.pack_registries import OPEN_VOCABULARIES, compose_vocabularies, reset_to
from src.core.alarms.catalog import AlarmCatalogEntry
from src.core.devices.enums import AlarmType
from src.core.observability.use_cases.event_kind import CommandKind


class _Alarm(BaseModel):
    type: AlarmType


@pytest.fixture
def clean_alarm_types():
    """Start and end with no registered alarm type, whatever the default product registered."""
    before = AlarmType.registered()
    AlarmType.reset()
    yield
    AlarmType.reset()
    AlarmType.register(before)


def _pack(pack_id: str, **vocabularies: tuple[str, ...]) -> SimpleNamespace:
    return SimpleNamespace(id=pack_id, vocabularies=vocabularies)


@pytest.mark.unit
@pytest.mark.usefixtures("clean_alarm_types")
class TestOpenVocabulary:
    def test_an_unregistered_value_is_refused(self) -> None:
        with pytest.raises(ValueError, match="buoy_leak"):
            AlarmType("buoy_leak")

    def test_a_registered_value_parses_and_serves(self) -> None:
        AlarmType.register(["offline", "buoy_leak"])

        assert AlarmType.registered() == ("buoy_leak",)  # a member's value is not registered again
        alarm = _Alarm(type="buoy_leak")
        assert alarm.type == "buoy_leak"
        assert alarm.model_dump(mode="json") == {"type": "buoy_leak"}
        assert AlarmType("buoy_leak") is AlarmType("buoy_leak")
        assert AlarmType("buoy_leak").name == "BUOY_LEAK"
        # The enum's own members are unchanged.
        assert "buoy_leak" not in {member.value for member in AlarmType}

    def test_a_registered_value_keys_a_dict_as_itself(self) -> None:
        AlarmType.register(["buoy_leak"])
        handlers = {AlarmType("buoy_leak"): "handler"}

        assert handlers[AlarmType("buoy_leak")] == "handler"

    def test_reset_forgets_the_value_and_its_member(self) -> None:
        AlarmType.register(["buoy_leak"])
        AlarmType("buoy_leak")

        AlarmType.reset()

        assert AlarmType.registered() == ()
        assert "buoy_leak" not in AlarmType._value2member_map_
        with pytest.raises(ValueError, match="buoy_leak"):
            AlarmType("buoy_leak")

    def test_one_vocabulary_s_values_do_not_parse_in_another(self) -> None:
        AlarmType.register(["buoy_leak"])

        with pytest.raises(ValueError, match="buoy_leak"):
            CommandKind("buoy_leak")


@pytest.mark.unit
class TestComposeVocabularies:
    def test_the_core_s_learned_alarm_type_is_always_composed(self) -> None:
        assert compose_vocabularies([]) == {"AlarmType": ("app_alarm",)}

    def test_values_are_kept_in_order_once_without_the_members(self) -> None:
        packs = [
            _pack("a", CommandKind=("open_valve", "identify"), AlarmType=("buoy_leak",)),
            _pack("b", CommandKind=("open_valve", "close_valve")),
        ]

        composed = compose_vocabularies(packs)  # type: ignore[arg-type]

        assert composed["CommandKind"] == ("open_valve", "close_valve")
        assert composed["AlarmType"] == ("app_alarm", "buoy_leak")
        assert "EventKind" not in composed

    def test_a_name_that_is_not_an_open_vocabulary_stops_startup_naming_the_pack(self) -> None:
        with pytest.raises(ValueError, match="'buoy'.*'CommandKinds'"):
            compose_vocabularies([_pack("buoy", CommandKinds=("open_valve",))])  # type: ignore[list-item]

    def test_the_open_vocabularies_are_the_four(self) -> None:
        assert set(OPEN_VOCABULARIES) == {"AlarmType", "CommandKind", "EventKind", "SourceSubsystem"}

    def test_a_catalog_s_alarm_type_parses_but_is_not_described(self) -> None:
        board = PackRegistration(
            id="buoy",
            alarm_catalogs=(AlarmCatalogEntry(feature_set="buoyctl", type_map={0: "buoy_leak"}),),
            alarm_thresholds=None,
        )

        described = reset_to([board])

        assert AlarmType("buoy_leak") == "buoy_leak"  # an alarm from the board builds
        assert "buoy_leak" not in described.get("AlarmType", ())
