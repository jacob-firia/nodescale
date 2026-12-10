# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The description lists each open vocabulary's values, the composed packs' included, sorted."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.vocabulary_order import SORTED_VOCABULARIES, describe_vocabularies, install
from src.composition.demo import create_app as create_demo_app
from src.composition.demo import packs as demo_packs
from src.composition.pack_registries import OPEN_VOCABULARIES
from src.core.asset_tags.constants import AssetTagType
from src.core.observability.use_cases.event_kind import CommandKind

pytestmark = pytest.mark.unit


def test_the_open_vocabularies_and_the_asset_tag_types_are_sorted() -> None:
    assert set(SORTED_VOCABULARIES) == {*OPEN_VOCABULARIES, AssetTagType.__name__}


def test_composed_values_are_added_and_only_the_vocabularies_are_reordered() -> None:
    description: dict[str, Any] = {
        "components": {
            "schemas": {
                "CommandKind": {"type": "string", "enum": ["set_property", "identify", "reboot"]},
                "Other": {"type": "string", "enum": ["b", "a"]},
                "EventKind": {"type": "object"},
            }
        }
    }

    describe_vocabularies(description, {"CommandKind": ("open_valve", "identify"), "Other": ("c",)})

    schemas = description["components"]["schemas"]
    assert schemas["CommandKind"]["enum"] == ["identify", "open_valve", "reboot", "set_property"]
    assert schemas["Other"]["enum"] == ["b", "a"]
    assert schemas["EventKind"] == {"type": "object"}


def test_a_description_without_components_is_left_alone() -> None:
    assert describe_vocabularies({"openapi": "3.1.0"}, {}) == {"openapi": "3.1.0"}


def test_the_served_description_is_the_composed_sorted_one() -> None:
    app = FastAPI()

    @app.get("/kind")
    def kind() -> CommandKind:
        return CommandKind.SET_PROPERTY

    install(app, {"CommandKind": ("open_valve",)})

    served = TestClient(app).get("/openapi.json").json()
    listed = served["components"]["schemas"]["CommandKind"]["enum"]
    assert listed == sorted([*(kind.value for kind in CommandKind), "open_valve"])
    assert app.openapi() is app.openapi()  # built once, like FastAPI's own


def test_the_reference_application_lists_its_members_and_its_packs_values_sorted() -> None:
    schemas = create_demo_app().openapi()["components"]["schemas"]
    declared = {
        name: {v for pack in demo_packs() for v in pack.vocabularies.get(name, ())} for name in OPEN_VOCABULARIES
    }
    declared["AlarmType"] |= {"app_alarm"}  # the core's own, every learned set's alarms carry it
    declared[AssetTagType.__name__] = {v for pack in demo_packs() for v in pack.tag_types}

    for name, vocabulary in {**OPEN_VOCABULARIES, AssetTagType.__name__: AssetTagType}.items():
        listed = schemas[name].get("enum", [])
        assert listed == sorted(listed), name
        assert set(listed) == {member.value for member in vocabulary} | declared.get(name, set()), name


def test_the_reference_application_lists_its_one_asset_tag_type() -> None:
    """The core has no tag types of its own; the reference application's pack declares one."""
    schema = create_demo_app().openapi()["components"]["schemas"][AssetTagType.__name__]

    assert schema["enum"] == ["inspection"]
    assert schema["type"] == "string"
